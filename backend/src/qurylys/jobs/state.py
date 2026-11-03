"""Job state machine: one legal-transition table, one function that applies it.

    PENDING    -> QUEUED | FAILED | CANCELLED
    QUEUED     -> PROCESSING | CANCELLED
    PROCESSING -> COMPLETED | PARTIALLY_COMPLETED | FAILED | RETRYING | CANCELLED
    RETRYING   -> QUEUED | PROCESSING | FAILED | CANCELLED
    terminal: COMPLETED, PARTIALLY_COMPLETED, FAILED, CANCELLED

Transitions are conditional UPDATEs (`WHERE status IN allowed_from`), so concurrent or
duplicate transitions are detected by the database, not by a racy read-then-write.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, select, update
from sqlalchemy.orm import Session

from qurylys.db.models import ProcessingJob

PENDING = "PENDING"
QUEUED = "QUEUED"
PROCESSING = "PROCESSING"
COMPLETED = "COMPLETED"
PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
FAILED = "FAILED"
CANCELLED = "CANCELLED"
RETRYING = "RETRYING"

TERMINAL = frozenset({COMPLETED, PARTIALLY_COMPLETED, FAILED, CANCELLED})

LEGAL_TRANSITIONS: dict[str, frozenset[str]] = {
    PENDING: frozenset({QUEUED, FAILED, CANCELLED}),
    QUEUED: frozenset({PROCESSING, CANCELLED}),
    # RETRYING -> PROCESSING: a RETRYING job may be claimed directly (worker claim accepts
    # QUEUED|RETRYING), in addition to the documented RETRYING -> QUEUED re-publish path.
    PROCESSING: frozenset({COMPLETED, PARTIALLY_COMPLETED, FAILED, RETRYING, CANCELLED}),
    RETRYING: frozenset({QUEUED, PROCESSING, FAILED, CANCELLED}),
    COMPLETED: frozenset(),
    PARTIALLY_COMPLETED: frozenset(),
    FAILED: frozenset(),
    CANCELLED: frozenset(),
}


class IllegalTransition(Exception):
    def __init__(self, from_status: str | None, to_status: str) -> None:
        super().__init__(f"illegal job transition {from_status} -> {to_status}")
        self.from_status = from_status
        self.to_status = to_status


def check_transition(from_status: str, to_status: str) -> None:
    """Pure check, raises IllegalTransition."""
    if to_status not in LEGAL_TRANSITIONS.get(from_status, frozenset()):
        raise IllegalTransition(from_status, to_status)


def _allowed_from(to_status: str) -> list[str]:
    return [src for src, targets in LEGAL_TRANSITIONS.items() if to_status in targets]


def transition(
    session: Session,
    job_id: uuid.UUID,
    to_status: str,
    *,
    guard: ColumnElement[bool] | None = None,
    **fields: Any,
) -> ProcessingJob:
    """Atomically move a job to `to_status`; raise IllegalTransition if not allowed.

    Extra `fields` (error_message, current_run_id...) are set in the same UPDATE. `guard` is an
    extra WHERE condition (zombie fencing: "my attempt is still the current one").
    Timestamps queued_at/started_at/finished_at are set automatically.
    """
    allowed = _allowed_from(to_status)
    if not allowed:
        raise IllegalTransition(None, to_status)
    now = datetime.now(UTC)
    values: dict[str, Any] = {"status": to_status, **fields}
    if to_status == QUEUED:
        values["queued_at"] = now
    elif to_status == PROCESSING:
        values["started_at"] = now
    elif to_status in TERMINAL:
        values["finished_at"] = now
    conditions = [ProcessingJob.id == job_id, ProcessingJob.status.in_(allowed)]
    if guard is not None:
        conditions.append(guard)
    stmt = (
        update(ProcessingJob)
        .where(*conditions)
        .values(**values)
        .returning(ProcessingJob)
        .execution_options(populate_existing=True)
    )
    job = session.execute(stmt).scalar_one_or_none()
    if job is None:
        current = session.scalar(select(ProcessingJob.status).where(ProcessingJob.id == job_id))
        raise IllegalTransition(current, to_status)
    return job
