"""Process-wide concurrency caps for heavy endpoints (finding #9).

Non-blocking: when every slot is taken the request is refused with 429 instead of queueing
unbounded work behind a slow client. A limit of 0 disables the cap.
"""

import contextlib
import threading
from collections.abc import Callable, Iterator

from qurylys.api.errors import ApiProblem

_lock = threading.Lock()
_slots: dict[str, tuple[int, threading.BoundedSemaphore]] = {}


def acquire_heavy_slot(name: str, limit: int) -> Callable[[], None]:
    """Take a slot now and return an idempotent ``release``. For work that can outlive the HTTP
    request (a computation that cannot be interrupted): the slot is released by whoever finishes
    the work, not when the request returns."""
    if limit <= 0:
        return lambda: None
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
    once = threading.Lock()
    released = False

    def release() -> None:
        nonlocal released
        with once:
            if released:
                return
            released = True
        sem.release()

    return release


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
