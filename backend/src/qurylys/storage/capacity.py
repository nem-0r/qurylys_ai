"""Local-disk admission; serialized staging makes concurrent writes count immediately."""

import contextlib
import fcntl
import os
import shutil
import stat
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from qurylys.core.config import get_settings
from qurylys.storage.base import StorageError


@dataclass(frozen=True)
class Capacity:
    free_bytes: int
    used_bytes: int
    min_free_bytes: int
    max_storage_bytes: int

    def allows(self, additional: int = 0) -> bool:
        return self.free_bytes - additional >= self.min_free_bytes and (
            not self.max_storage_bytes or self.used_bytes + additional <= self.max_storage_bytes
        )


class _Usage:
    """Cached `used_bytes` for one storage root.

    Walking the tree is O(files). It happens at most once per TTL (outside the staging
    lock, serialized per root by `walk_lock`). Within the TTL `stage()` adds the bytes it
    wrote and `discard()` subtracts them, so same-process writes count immediately.
    Other processes' writes become visible at the next refresh (bounded drift = TTL).
    """

    def __init__(self) -> None:
        self.walk_lock = threading.Lock()
        self.mutex = threading.Lock()
        self.used = 0
        self.at: float | None = None  # monotonic time of the last walk; None = never walked
        self.dirty = False


_usage: dict[Path, _Usage] = {}
_usage_guard = threading.Lock()
_WALKS = 0  # observability for tests/metrics: number of full tree walks performed


def _entry(root: Path) -> _Usage:
    with _usage_guard:
        return _usage.setdefault(root.resolve(), _Usage())


def reset_usage_cache() -> None:
    with _usage_guard:
        _usage.clear()


def _walk(root: Path) -> int:
    """Count regular files without following links; fail closed on traversal errors."""
    global _WALKS
    _WALKS += 1
    used = 0
    pending = [root]
    while pending:
        directory = pending.pop()
        with contextlib.suppress(FileNotFoundError), os.scandir(directory) as entries:
            for entry in entries:
                # Promotion/discard and health probes may remove entries mid-scan.
                with contextlib.suppress(FileNotFoundError):
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(Path(entry.path))
                    elif stat.S_ISREG(info.st_mode):
                        used += info.st_size
    return used


def refresh_usage(root: Path) -> None:
    """Walk if the cached value is missing, dirty or older than the TTL. NEVER call this
    while holding `staging_lock`: the walk can take seconds on a large tree."""
    entry = _entry(root)
    ttl = get_settings().storage_usage_ttl_s

    def fresh() -> bool:
        return entry.at is not None and not entry.dirty and time.monotonic() - entry.at < ttl

    if fresh():
        return
    with entry.walk_lock:  # one walker; others wait and then reuse its result
        if fresh():
            return
        with entry.mutex:
            entry.dirty = False  # adjustments after this point are applied on top of the walk
        used = _walk(root)
        with entry.mutex:
            entry.used = used
            entry.at = time.monotonic()


def adjust_usage(root: Path, delta: int) -> None:
    entry = _entry(root)
    with entry.mutex:
        entry.used = max(0, entry.used + delta)


def invalidate_usage(root: Path) -> None:
    """Out-of-band deletion (cleanup/delete): the next refresh re-walks. Keeps the old value
    so a caller holding the staging lock can still decide without walking."""
    entry = _entry(root)
    with entry.mutex:
        entry.dirty = True


def _cached_used(root: Path) -> int:
    entry = _entry(root)
    with entry.mutex:
        return entry.used


def capacity(root: Path) -> Capacity:
    """Cached usage (refreshed at most once per TTL, never under the staging lock)."""
    refresh_usage(root)
    return _capacity_from_cache(root)


def _capacity_from_cache(root: Path) -> Capacity:
    settings = get_settings()
    return Capacity(
        shutil.disk_usage(root).free,
        _cached_used(root),
        settings.storage_min_free_bytes,
        settings.storage_max_bytes,
    )


def admit(root: Path, additional: int, *, locked: bool = False) -> None:
    """Admission check. With `locked=True` (caller holds the staging lock) the cached usage
    is used as is and no walk is ever performed; otherwise the cache is refreshed first."""
    try:
        state = _capacity_from_cache(root) if locked else capacity(root)
        if not state.allows(additional):
            raise StorageError("storage capacity threshold reached")
    except OSError as exc:
        raise StorageError("storage capacity unavailable") from exc


@contextmanager
def staging_lock(root: Path) -> Iterator[None]:
    """All staging creation and cleanup share this stable lock inode."""
    fd = os.open(root / ".staging.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)
