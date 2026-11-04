"""Periodic DB housekeeping, callable from Celery beat / cron."""

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker


def purge_idempotency_records(
    session_factory: sessionmaker[Session], *, retention_hours: int = 72
) -> int:
    """Delete idempotency records older than `retention_hours`; returns the number deleted.

    Wire into beat with a task that calls this with SessionLocal (e.g. hourly).
    """
    with session_factory.begin() as s:
        n = s.scalar(
            text("SELECT purge_idempotency_records(make_interval(hours => :h))"),
            {"h": retention_hours},
        )
    return int(n or 0)
