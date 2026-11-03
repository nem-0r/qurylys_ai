"""Process-wide concurrency caps for heavy endpoints (finding #9).

Non-blocking: when every slot is taken the request is refused with 429 instead of queueing
unbounded work behind a slow client. A limit of 0 disables the cap.
"""

import contextlib
import threading
from collections.abc import Iterator

from qurylys.api.errors import ApiProblem

_lock = threading.Lock()
_slots: dict[str, tuple[int, threading.BoundedSemaphore]] = {}


@contextlib.contextmanager
def heavy_slot(name: str, limit: int) -> Iterator[None]:
    if limit <= 0:
        yield
        return
    with _lock:
        current = _slots.get(name)
        if current is None or current[0] != limit:
            current = (limit, threading.BoundedSemaphore(limit))
            _slots[name] = current
        sem = current[1]
    if not sem.acquire(blocking=False):
        raise ApiProblem(
            429,
            "too-many-requests",
            "Too many concurrent requests",
            f"At most {limit} concurrent {name} operations; retry shortly",
            code="E_BUSY",
        )
    try:
        yield
    finally:
        sem.release()
