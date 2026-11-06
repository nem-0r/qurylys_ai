"""Asynchronous start of a review session.

``POST /projects/{id}/reviews`` only *seeds* the session (one checkpoint carrying project id and
``phase="starting"``) and hands the long part (validation + optional model analysis, up to the
first human interrupt) to a background task, ``run_start``. The seeded checkpoint is an ordinary
resumable checkpoint, so ``/recover`` works for a start that died, and a redelivered task simply
continues from the last checkpoint (``run_start`` is idempotent).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from langgraph.graph import START

from qurylys.agents.review_graph.runtime import ReviewRuntime

log = logging.getLogger(__name__)

_NS = uuid.UUID("6f0c1e7e-5a52-4c36-9a45-0d2f5f4f9a11")


def config(session_id: str | uuid.UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(session_id)}}


def session_id_for(project_id: uuid.UUID, idempotency_key: str | None) -> uuid.UUID:
    """Stable id for a client-supplied key (idempotent start); random without a key."""
    if not idempotency_key:
        return uuid.uuid4()
    return uuid.uuid5(_NS, f"{project_id}:{idempotency_key}")


def seed_session(rt: ReviewRuntime, session_id: uuid.UUID, project_id: uuid.UUID) -> bool:
    """Create the session checkpoint unless it exists. True iff this call created it."""
    cfg = config(session_id)
    with rt.lock(str(session_id)) as got:
        if not got:
            return False  # a concurrent identical start is seeding it
        if rt.graph.get_state(cfg).values:
            return False
        rt.graph.update_state(
            cfg,
            {
                "session_id": str(session_id),
                "project_id": str(project_id),
                "decisions": [],
                "phase": "starting",
            },
            as_node=START,
        )
        return True


def _error_config(session_id: str | uuid.UUID) -> dict[str, Any]:
    return config(f"{session_id}:start-error")


def mark_failed(rt: ReviewRuntime, session_id: str, message: str) -> None:
    """Record a start crash (best effort). It goes to a sibling checkpoint thread, never into the
    session's own thread: writing there would re-derive the graph's `next` and could skip the
    node that failed, which `/recover` must re-run."""
    try:
        rt.graph.update_state(
            _error_config(session_id), {"start_error": message[:500]}, as_node=START
        )
    except Exception:
        log.exception("could not record start failure of review session %s", session_id)


def start_error(rt: ReviewRuntime, session_id: str | uuid.UUID) -> str | None:
    try:
        value = rt.graph.get_state(_error_config(session_id)).values.get("start_error")
    except Exception:
        return None
    return str(value) if value else None


def run_start(rt: ReviewRuntime, session_id: str) -> str:
    """Run the graph to its first interrupt (or the report). -> done|noop|busy|failed."""
    cfg = config(session_id)
    with rt.lock(session_id) as got:
        if not got:
            return "busy"
        snap = rt.graph.get_state(cfg)
        if not snap.values:
            return "noop"
        if snap.interrupts or (snap.values.get("report") is not None and not snap.next):
            return "noop"  # redelivered after success
        try:
            rt.graph.invoke(None, cfg)
        except Exception as exc:
            log.exception("review session %s failed while starting", session_id)
            mark_failed(rt, session_id, f"{type(exc).__name__}: {exc}")
            return "failed"
        return "done"
