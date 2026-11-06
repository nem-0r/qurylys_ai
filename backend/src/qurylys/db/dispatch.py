"""Publication lease: bound repeated reconciler publication across processes and restarts.

This is a publish-rate limiter (one republish per target per lease window), NOT a lock on the
work itself: execution safety comes from the fenced claims in the task code.
"""

import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import delete, func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from qurylys.db.models import TaskDispatchLease

DEFAULT_DISPATCH_LEASE_S = 600
SessionFactory = Callable[[], Session]


def claim_dispatch_counted(
    session_factory: SessionFactory,
    kind: str,
    target: uuid.UUID,
    *,
    lease_s: float = DEFAULT_DISPATCH_LEASE_S,
) -> tuple[uuid.UUID, int] | None:
    """Claim the publication lease; returns (token, publications so far incl. this one)."""
    if lease_s <= 0:
        raise ValueError("Dispatch lease must be positive")
    token = uuid.uuid4()
    expires = func.now() + timedelta(seconds=lease_s)
    statement = (
        insert(TaskDispatchLease)
        .values(kind=kind, target_id=target, token=token, expires_at=expires, publish_count=1)
        .on_conflict_do_update(
            index_elements=[TaskDispatchLease.kind, TaskDispatchLease.target_id],
            set_={
                "token": token,
                "expires_at": expires,
                "publish_count": TaskDispatchLease.publish_count + 1,
            },
            where=TaskDispatchLease.expires_at <= func.now(),
        )
        .returning(TaskDispatchLease.token, TaskDispatchLease.publish_count)
    )
    with session_factory() as session, session.begin():
        row = session.execute(statement).first()
    return None if row is None else (row[0], int(row[1]))


def claim_dispatch(
    session_factory: SessionFactory,
    kind: str,
    target: uuid.UUID,
    *,
    lease_s: float = DEFAULT_DISPATCH_LEASE_S,
) -> uuid.UUID | None:
    claimed = claim_dispatch_counted(session_factory, kind, target, lease_s=lease_s)
    return None if claimed is None else claimed[0]


def release_dispatch(
    session_factory: SessionFactory,
    kind: str,
    target: uuid.UUID,
    token: uuid.UUID,
) -> None:
    """Give the lease back after a failed publish: expire it now and un-count the attempt.

    An old failed publisher must never release a replacement publisher's lease (token match).
    """
    with session_factory() as session, session.begin():
        session.execute(
            update(TaskDispatchLease)
            .where(
                TaskDispatchLease.kind == kind,
                TaskDispatchLease.target_id == target,
                TaskDispatchLease.token == token,
            )
            .values(
                expires_at=func.now(),
                publish_count=func.greatest(TaskDispatchLease.publish_count - 1, 0),
            )
        )


def purge_expired_dispatch_leases(
    session_factory: SessionFactory, *, retention: timedelta = timedelta(days=1)
) -> int:
    """Delete leases that expired more than `retention` ago (called by the beat purge task)."""
    with session_factory() as session, session.begin():
        result = session.execute(
            delete(TaskDispatchLease).where(TaskDispatchLease.expires_at < func.now() - retention)
        )
        return int(getattr(result, "rowcount", 0) or 0)
