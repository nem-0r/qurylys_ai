"""Durable recovery of research runs from PostgreSQL state alone (B3 #9).

A run's continuation lives only in a Celery message. If that message is lost (broker flush,
worker restart before the re-enqueue, enqueue failure after the resume commit) the run would sit
`in_progress` forever. The reconciler, scheduled by beat, finds such runs from the database and
republishes `run_batch`. Re-publishing is always safe: calls are claimed by conditional UPDATE
with fencing tokens, and `execute_run` only recovers claims whose lease expired (#10).

A run is *idle* when nothing about it changed for `idle_s`: no call was claimed or finished and
the run itself did not start/resume. An actively working run touches `model_call` at least every
call, so it is never republished while alive.
"""

import logging
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.dispatch import (
    DEFAULT_DISPATCH_LEASE_S,
    claim_dispatch_counted,
    release_dispatch,
)
from qurylys.db.research_models import ExperimentRun, ModelCall
from qurylys.research.experiments import DEFAULT_LEASE_S

log = logging.getLogger(__name__)

DEFAULT_IDLE_S = 600.0  # > the slowest single call incl. retries' backoff is not required: any
# claim/finish refreshes activity; this only has to exceed one call's wall time.


MAX_REPUBLISHES = 5  # publications per run (per dispatch-lease row lifetime) before giving up
GIVE_UP_REASON = (
    f"reconciler republished this run {MAX_REPUBLISHES} times without it finishing; "
    "giving up (inspect the worker, then start a new run)"
)


def _give_up(session_factory: sessionmaker[Session], run_id: uuid.UUID) -> None:
    with session_factory.begin() as s:
        s.execute(
            update(ExperimentRun)
            .where(ExperimentRun.id == run_id, ExperimentRun.status == "in_progress")
            .values(status="failed", failure_reason=GIVE_UP_REASON, finished_at=func.now())
        )


def _idle_runs(session: Session, idle_s: float) -> list[Any]:
    last_call = (
        select(
            ModelCall.experiment_run_id.label("run_id"),
            func.greatest(func.max(ModelCall.started_at), func.max(ModelCall.finished_at)).label(
                "last_at"
            ),
            func.count().filter(ModelCall.status == "pending").label("pending"),
            func.count().filter(ModelCall.status == "started").label("started"),
            func.max(ModelCall.started_at).filter(ModelCall.status == "started").label("claim_at"),
        )
        .join(ExperimentRun, ExperimentRun.id == ModelCall.experiment_run_id)
        .where(ExperimentRun.status == "in_progress")
        .group_by(ModelCall.experiment_run_id)
        .subquery()
    )
    # greatest() ignores NULLs; created_at is the floor for a run nothing ever touched
    activity = func.greatest(
        last_call.c.last_at, ExperimentRun.started_at, ExperimentRun.created_at
    )
    idle = activity <= func.now() - func.make_interval(0, 0, 0, 0, 0, 0, idle_s)
    # with only claimed calls left, wait for the lease to expire before republishing
    lease_over = func.coalesce(last_call.c.claim_at, ExperimentRun.created_at) <= (
        func.now() - func.make_interval(0, 0, 0, 0, 0, 0, DEFAULT_LEASE_S)
    )
    return list(
        session.execute(
            select(ExperimentRun.id)
            .join(last_call, last_call.c.run_id == ExperimentRun.id)
            .where(
                ExperimentRun.status == "in_progress",
                idle,
                (last_call.c.pending > 0)
                | ((last_call.c.started > 0) & lease_over)
                # Last call may commit before worker death loses finalization.
                # execute_run finalizes without repeating any terminal call.
                | ((last_call.c.pending == 0) & (last_call.c.started == 0)),
            )
            .order_by(ExperimentRun.created_at)
        ).scalars()
    )


def reconcile_runs(
    session_factory: sessionmaker[Session],
    enqueue: Callable[[uuid.UUID], None],
    *,
    idle_s: float = DEFAULT_IDLE_S,
    dispatch_lease_s: float = DEFAULT_DISPATCH_LEASE_S,
) -> list[uuid.UUID]:
    """Republish idle in-progress runs; returns the ids that were published. An enqueue failure
    leaves the run eligible for the next pass. A run that is still idle after MAX_REPUBLISHES
    publications is marked failed with a reason instead of being republished forever."""
    with session_factory() as s:
        candidates = _idle_runs(s, idle_s)
    published: list[uuid.UUID] = []
    for run_id in candidates:
        claimed = claim_dispatch_counted(
            session_factory, "research", run_id, lease_s=dispatch_lease_s
        )
        if claimed is None:
            continue
        token, publications = claimed
        if publications > MAX_REPUBLISHES:
            _give_up(session_factory, run_id)
            log.error(
                "research reconciler: run %s failed after %d republishes", run_id, MAX_REPUBLISHES
            )
            continue
        try:
            enqueue(run_id)
        except Exception:
            release_dispatch(session_factory, "research", run_id, token)
            log.exception("research reconciler: cannot publish run %s", run_id)
            continue
        published.append(run_id)
    return published
