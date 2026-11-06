"""Bound repeated reconciler publication durably across processes and restarts."""

import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from qurylys.db.models import TaskDispatchLease

DEFAULT_DISPATCH_LEASE_S = 600
SessionFactory = Callable[[], Session]


def claim_dispatch(
    session_factory: SessionFactory,
    kind: str,
    target: uuid.UUID,
    *,
    lease_s: float = DEFAULT_DISPATCH_LEASE_S,
) -> uuid.UUID | None:
    if lease_s <= 0:
        raise ValueError("Dispatch lease must be positive")
    token = uuid.uuid4()
    expires = func.now() + timedelta(seconds=lease_s)
    statement = (
        insert(TaskDispatchLease)
        .values(kind=kind, target_id=target, token=token, expires_at=expires)
        .on_conflict_do_update(
            index_elements=[TaskDispatchLease.kind, TaskDispatchLease.target_id],
            set_={"token": token, "expires_at": expires},
            where=TaskDispatchLease.expires_at <= func.now(),
        )
        .returning(TaskDispatchLease.token)
    )
    with session_factory() as session, session.begin():
        return session.scalar(statement)


def release_dispatch(
    session_factory: SessionFactory,
    kind: str,
    target: uuid.UUID,
    token: uuid.UUID,
) -> None:
    # An old failed publisher must never release a replacement publisher's lease.
    with session_factory() as session, session.begin():
        session.execute(
            delete(TaskDispatchLease).where(
                TaskDispatchLease.kind == kind,
                TaskDispatchLease.target_id == target,
                TaskDispatchLease.token == token,
            )
        )
