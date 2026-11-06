"""Live-call fencing independent of a model's per-I/O HTTP timeout.

One extra autocommit connection per concurrent invocation holds a session lock
keyed by its fresh claim token, not the logical call. An explicit force-resume
can therefore create a replacement claim while the old worker is still alive.
ordinary claim/ledger transactions remain short. A dead worker releases its lock.
Loss of the lock connection during remote inference is still a partition case:
the existing claim token fences stale writes, but remote billing is at-least-once.
"""

import hashlib
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

log = logging.getLogger(__name__)


def claim_lock_key(claim_token: Any) -> int:
    digest = hashlib.sha256(f"qurylys:research:live-claim:{claim_token}".encode()).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


@contextmanager
def live_call_lock(session_factory: sessionmaker[Session], claim_token: Any) -> Iterator[bool]:
    with session_factory() as session:
        engine = session.get_bind().engine
    key = claim_lock_key(claim_token)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        try:
            acquired = bool(connection.scalar(select(func.pg_try_advisory_lock(key))))
        except BaseException:
            # The server may have acquired it before an acknowledgement was lost.
            connection.invalidate()
            raise
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    connection.execute(select(func.pg_advisory_unlock(key)))
                except Exception as exc:
                    # Never return a possibly locked physical connection to the pool.
                    connection.invalidate()
                    log.warning(
                        "research.claim_unlock_failed", extra={"error_type": type(exc).__name__}
                    )
