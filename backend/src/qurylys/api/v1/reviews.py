"""Review sessions (BP-08): start, inspect and resume the LangGraph review workflow.

- ``POST /projects/{id}/reviews`` seeds a session (thread_id = session id), answers 202 at once
  with status ``starting`` and a background Celery task runs the graph to the first human
  interrupt (validation + optional model analysis can take 30 s+). Poll ``GET /reviews/{id}``.
  An ``Idempotency-Key`` header makes the start idempotent (same key -> same session).
- ``GET /reviews/{session_id}`` reads the checkpointed state: pending item, progress, history.
- ``POST /reviews/{session_id}/resume`` applies one decision to the pending finding and runs to
  the next interrupt / report. Concurrent resumes are serialized by a per-session lock; the
  loser gets 409, as does a decision for a finding that is not the pending one.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Response
from langgraph.types import Command
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from qurylys.agents.guard import GuardedChat
from qurylys.agents.model import ChatSettings, build_guarded_chat
from qurylys.agents.review_graph import ReviewRuntime, SqlReviewBackend, build_postgres_runtime
from qurylys.agents.review_graph.runtime import libpq_conninfo
from qurylys.agents.review_graph.start import mark_failed, seed_session, session_id_for, start_error
from qurylys.api.errors import ApiProblem
from qurylys.api.v1.projects import get_project_or_404
from qurylys.core.config import get_settings
from qurylys.db.models import Project
from qurylys.db.session import SessionLocal, get_db
from qurylys.inference.base import LlmCallError
from qurylys.jobs import dispatch
from qurylys.research.ledger import DbLedgerWriter

log = logging.getLogger(__name__)
router = APIRouter(tags=["reviews"])
Db = Annotated[Session, Depends(get_db)]


# --------------------------------------------------------------------------- runtime wiring


def _chat_for_project(project_id: str) -> GuardedChat | None:
    """A budget-guarded chat model for the project, or None (no model configured/usable)."""
    config = ChatSettings().model_config_or_none()
    if config is None:
        return None
    try:
        with SessionLocal() as s:
            project = s.get(Project, uuid.UUID(project_id))
            allow = bool(project and project.allow_hosted_llm)
        return build_guarded_chat(
            config,
            get_settings(),
            DbLedgerWriter(SessionLocal),
            project_id=project_id,
            project_allows_hosted=allow,
        )
    except (LlmCallError, ValueError):
        return None


@lru_cache
def _default_runtime() -> ReviewRuntime:
    return build_postgres_runtime(
        libpq_conninfo(get_settings().database_url),
        SqlReviewBackend(SessionLocal),
        SessionLocal,
        chat_provider=_chat_for_project,
    )


def get_review_runtime() -> ReviewRuntime:
    return _default_runtime()


Runtime = Annotated[ReviewRuntime, Depends(get_review_runtime)]

StartDispatcher = Callable[[uuid.UUID], None]


def get_start_dispatcher() -> StartDispatcher:
    """Hands a seeded session to the background worker (overridden in tests)."""
    return dispatch.enqueue_review_start


Dispatcher = Annotated[StartDispatcher, Depends(get_start_dispatcher)]

# A start with no checkpoint progress for this long is treated as dead (worker lost and not
# redelivered): reported as stalled + resumable so the client can POST /recover.
START_STALE_AFTER = timedelta(minutes=10)


# --------------------------------------------------------------------------- schemas


class ResumeBody(BaseModel):
    decision: Literal["confirm", "dismiss", "correct"]
    finding_id: uuid.UUID
    expected_version: int = Field(ge=1)
    comment: str | None = Field(default=None, max_length=2000)
    corrected_value: str | None = Field(default=None, max_length=500)
    field_id: uuid.UUID | None = None
    # latest field_review.seq of the corrected field as shown in the interrupt payload
    expected_field_seq: int | None = Field(default=None, ge=0)
    reviewer: str = Field(default="local", min_length=1, max_length=120)

    @model_validator(mode="after")
    def _correct_needs_value(self) -> ResumeBody:
        if self.decision == "correct" and not (self.corrected_value or "").strip():
            raise ValueError("corrected_value is required for decision=correct")
        if self.decision == "correct" and self.expected_field_seq is None:
            raise ValueError("expected_field_seq is required for decision=correct")
        return self


class ReviewSessionOut(BaseModel):
    session_id: uuid.UUID
    project_id: uuid.UUID
    # starting: seeded, background task running; pending_decision: waiting for a human;
    # failed: the background start crashed (resumable -> POST /recover); stalled: died later
    status: Literal["starting", "pending_decision", "completed", "failed", "stalled"]
    error: str | None = None
    # stalled/failed sessions with a checkpoint to continue from; POST /reviews/{id}/recover
    resumable: bool = False
    pending: dict[str, Any] | None
    progress: dict[str, Any]
    history: list[dict[str, Any]]
    report: dict[str, Any] | None


# --------------------------------------------------------------------------- helpers


def _config(session_id: uuid.UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(session_id)}}


def _advance(rt: ReviewRuntime, graph_input: Any, session_id: uuid.UUID) -> bool:
    """Run the graph; a crash inside a node leaves a checkpoint, so it is reported as a
    stalled (resumable) session by the caller's `_view`, not as an opaque 500."""
    try:
        rt.graph.invoke(graph_input, _config(session_id))
    except Exception:
        log.exception("review session %s stalled inside a node", session_id)
        return False
    return True


def _is_stale(created_at: str | None) -> bool:
    if not created_at:
        return False
    try:
        ts = datetime.fromisoformat(created_at)
    except ValueError:
        return False
    return datetime.now(UTC) - ts > START_STALE_AFTER


def _view(rt: ReviewRuntime, session_id: uuid.UUID) -> ReviewSessionOut:
    snap = rt.graph.get_state(_config(session_id))
    values: dict[str, Any] = dict(snap.values or {})
    if not values:
        raise ApiProblem(404, "not-found", "Review session not found")
    pending = snap.interrupts[0].value if snap.interrupts else None
    report = values.get("report")
    status: Literal["starting", "pending_decision", "completed", "failed", "stalled"]
    error: str | None = None
    stage: str | None = snap.next[0] if snap.next else None
    if pending is not None:
        status, stage = "pending_decision", "human_review"
    elif report is not None and not snap.next:
        status, stage = "completed", "done"
    elif values.get("phase") == "starting" and (error := start_error(rt, session_id)):
        status = "failed"
    elif values.get("phase") == "starting" and not _is_stale(snap.created_at):
        status = "starting"
    else:
        status = "stalled"  # interrupted mid-node (process died); continue via /recover
    history = list(values.get("decisions", []))
    return ReviewSessionOut(
        session_id=session_id,
        project_id=uuid.UUID(values["project_id"]),
        status=status,
        resumable=status in ("stalled", "failed") and bool(snap.next),
        error=error if status == "failed" else None,
        pending=pending,
        progress={
            "iteration": values.get("iteration", 0),
            "decisions_made": len(history),
            "decisions_applied": sum(1 for d in history if d["outcome"] == "applied"),
            "open_in_queue": len(values.get("queue", [])),
            "validation_status": (values.get("validation") or {}).get("status"),
            "stage": stage,
        },
        history=history,
        report=report,
    )


# --------------------------------------------------------------------------- endpoints


@router.post("/projects/{project_id}/reviews", status_code=202, response_model=ReviewSessionOut)
def start_review(
    project_id: uuid.UUID,
    response: Response,
    db: Db,
    rt: Runtime,
    dispatcher: Dispatcher,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
) -> ReviewSessionOut:
    """Seed the session and return at once (status ``starting``); the graph runs in a worker."""
    get_project_or_404(db, project_id)
    session_id = session_id_for(project_id, idempotency_key)
    response.headers["Location"] = f"/api/v1/reviews/{session_id}"
    if not seed_session(rt, session_id, project_id):
        # idempotent replay (or a concurrent identical start): report the existing session
        try:
            return _view(rt, session_id)
        except ApiProblem:
            raise ApiProblem(
                409, "review-in-progress", "Review session is being created",
                "Retry in a moment",
            ) from None  # fmt: skip
    try:
        dispatcher(session_id)
    except Exception:
        log.exception("could not enqueue review session %s", session_id)
        mark_failed(rt, str(session_id), "could not enqueue the background start")
    return _view(rt, session_id)


@router.get("/reviews/{session_id}", response_model=ReviewSessionOut)
def get_review(session_id: uuid.UUID, rt: Runtime) -> ReviewSessionOut:
    return _view(rt, session_id)


@router.post("/reviews/{session_id}/resume", response_model=ReviewSessionOut)
def resume_review(session_id: uuid.UUID, body: ResumeBody, rt: Runtime) -> ReviewSessionOut:
    with rt.lock(str(session_id)) as got:
        if not got:
            raise ApiProblem(
                409, "review-in-progress", "Review session busy",
                "Another resume is being processed for this session",
            )  # fmt: skip
        current = _view(rt, session_id)  # 404 if unknown; read under the lock
        if current.status != "pending_decision" or current.pending is None:
            raise ApiProblem(
                409, "not-pending", "Nothing to decide",
                f"The session is {current.status}; there is no pending finding",
            )  # fmt: skip
        pending_id = current.pending["finding"]["id"]
        if str(body.finding_id) != pending_id:
            raise ApiProblem(
                409, "not-pending", "Finding is not pending",
                "The decision targets a finding that is not the one awaiting review",
                pending_finding_id=pending_id,
            )  # fmt: skip
        payload = body.model_dump(mode="json")
        _advance(rt, Command(resume=payload), session_id)
        out = _view(rt, session_id)
    last = out.history[-1] if out.history else None
    if last is not None and last["outcome"] == "rejected" and last.get("problem"):
        p = last["problem"]
        # State advanced (the item is re-presented with fresh data); the client reloads.
        raise ApiProblem(
            int(p["status"]), str(p["slug"]), "Decision rejected", p.get("detail"),
            pending_finding_id=(out.pending or {}).get("finding", {}).get("id"),
        )  # fmt: skip
    return out


@router.post("/reviews/{session_id}/recover", response_model=ReviewSessionOut)
def recover_review(session_id: uuid.UUID, rt: Runtime) -> ReviewSessionOut:
    """Continue a `stalled` session from its last checkpoint (the node that died is re-run; a
    decision that was already committed is recognised and not applied twice)."""
    with rt.lock(str(session_id)) as got:
        if not got:
            raise ApiProblem(
                409, "review-in-progress", "Review session busy",
                "Another request is being processed for this session",
            )  # fmt: skip
        current = _view(rt, session_id)  # 404 if unknown
        if not current.resumable:
            raise ApiProblem(
                409, "not-stalled", "Nothing to recover",
                f"The session is {current.status}; only a stalled session with a checkpoint "
                "can be recovered",
            )  # fmt: skip
        _advance(rt, None, session_id)
        return _view(rt, session_id)
