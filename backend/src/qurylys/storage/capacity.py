"""Local-disk admission; serialized staging makes concurrent writes count immediately."""

import contextlib
import fcntl
import os
import shutil
import stat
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


def capacity(root: Path) -> Capacity:
    """Count regular files without following links; fail closed on traversal errors."""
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
    settings = get_settings()
    return Capacity(
        shutil.disk_usage(root).free,
        used,
        settings.storage_min_free_bytes,
        settings.storage_max_bytes,
    )


def admit(root: Path, additional: int) -> None:
    try:
        if not capacity(root).allows(additional):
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
