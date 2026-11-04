"""Review sessions (BP-08): start, inspect and resume the LangGraph review workflow.

- ``POST /projects/{id}/reviews`` starts a session (thread_id = session id) and runs until the
  first human interrupt or the final report.
- ``GET /reviews/{session_id}`` reads the checkpointed state: pending item, progress, history.
- ``POST /reviews/{session_id}/resume`` applies one decision to the pending finding and runs to
  the next interrupt / report. Concurrent resumes are serialized by a per-session lock; the
  loser gets 409, as does a decision for a finding that is not the pending one.
"""

from __future__ import annotations

import logging
import uuid
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from langgraph.types import Command
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from qurylys.agents.guard import GuardedChat
from qurylys.agents.model import ChatSettings, build_guarded_chat
from qurylys.agents.review_graph import ReviewRuntime, SqlReviewBackend, build_postgres_runtime
from qurylys.agents.review_graph.runtime import libpq_conninfo
from qurylys.api.errors import ApiProblem
from qurylys.api.v1.projects import get_project_or_404
from qurylys.core.config import get_settings
from qurylys.db.models import Project
from qurylys.db.session import SessionLocal, get_db
from qurylys.inference.base import LlmCallError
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
    status: Literal["awaiting_review", "completed", "stalled"]
    # stalled sessions with a checkpoint to continue from; POST /reviews/{id}/recover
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


def _view(rt: ReviewRuntime, session_id: uuid.UUID) -> ReviewSessionOut:
    snap = rt.graph.get_state(_config(session_id))
    values: dict[str, Any] = dict(snap.values or {})
    if not values:
        raise ApiProblem(404, "not-found", "Review session not found")
    pending = snap.interrupts[0].value if snap.interrupts else None
    report = values.get("report")
    status: Literal["awaiting_review", "completed", "stalled"]
    if pending is not None:
        status = "awaiting_review"
    elif report is not None and not snap.next:
        status = "completed"
    else:
        status = "stalled"  # interrupted mid-node (process died); continue via /recover
    history = list(values.get("decisions", []))
    return ReviewSessionOut(
        session_id=session_id,
        project_id=uuid.UUID(values["project_id"]),
        status=status,
        resumable=status == "stalled" and bool(snap.next),
        pending=pending,
        progress={
            "iteration": values.get("iteration", 0),
            "decisions_made": len(history),
            "decisions_applied": sum(1 for d in history if d["outcome"] == "applied"),
            "open_in_queue": len(values.get("queue", [])),
            "validation_status": (values.get("validation") or {}).get("status"),
        },
        history=history,
        report=report,
    )


# --------------------------------------------------------------------------- endpoints


@router.post("/projects/{project_id}/reviews", status_code=201, response_model=ReviewSessionOut)
def start_review(
    project_id: uuid.UUID, response: Response, db: Db, rt: Runtime
) -> ReviewSessionOut:
    get_project_or_404(db, project_id)
    session_id = uuid.uuid4()
    ok = _advance(
        rt,
        {"session_id": str(session_id), "project_id": str(project_id), "decisions": []},
        session_id,
    )
    response.headers["Location"] = f"/api/v1/reviews/{session_id}"
    try:
        return _view(rt, session_id)
    except ApiProblem:
        if ok:
            raise
        # failed before the first checkpoint: nothing to recover, say so (not a misleading 404)
        raise ApiProblem(
            503, "review-start-failed", "Review could not start", "Retry starting the review"
        ) from None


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
        if current.status != "awaiting_review" or current.pending is None:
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
