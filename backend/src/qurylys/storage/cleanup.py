"""Explicit, dry-run-by-default cleanup of this implementation's abandoned staging.

No original, derived artifact, or database row is ever removed.

About `references`: `Document.storage_key` holds originals-relative keys, and a staged file
leaves `tmp/` the moment it is promoted (hard link, then unlink), so no DB row ever names a
`tmp/upload-*.part` file. The callable therefore cannot protect individual staging files; its
real function is a fail-closed gate: if the database is unreachable the exception propagates
and nothing is deleted. Names it does return (basename, `tmp/<name>` or absolute) are skipped.
Protection of in-flight uploads comes from the flock lease and the grace period, not from it.
"""

import fcntl
import math
import os
import re
import stat
import time
from collections.abc import Callable, Collection
from pathlib import Path

from qurylys.storage.capacity import invalidate_usage, staging_lock

_NAME = re.compile(r"upload-[a-z0-9_]{8}\.part\Z")


def cleanup_staging(
    root: Path,
    references: Callable[[], Collection[str]],
    *,
    grace_seconds: float = 86400,
    dry_run: bool = True,
) -> list[str]:
    """Return eligible basenames, deleting only when explicitly requested.

    Names in references (basename, `tmp/<name>` or absolute path) are skipped; see module docs.
    Retained flock leases protect writers AND post-stage inspectors past the grace.
    Directory descriptors and O_NOFOLLOW prohibit symlink traversal during removal.
    """
    if grace_seconds < 0 or not math.isfinite(grace_seconds):
        raise ValueError("grace_seconds must be finite and nonnegative")
    eligible = []
    with staging_lock(root):
        refs = set(references())  # mandatory successful DB-reference check
        directory = os.open(root / "tmp", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name in os.listdir(directory):
                if not _NAME.fullmatch(name):
                    continue
                if {name, f"tmp/{name}", str(root / "tmp" / name)} & refs:
                    continue
                try:
                    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
                except OSError:
                    continue
                try:
                    info = os.fstat(fd)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        continue
                    if time.time() - info.st_mtime < grace_seconds:
                        continue
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        continue
                    current = os.stat(name, dir_fd=directory, follow_symlinks=False)
                    if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                        continue
                    eligible.append(name)
                    if not dry_run:
                        os.unlink(name, dir_fd=directory)
                        invalidate_usage(root)
                finally:
                    os.close(fd)
        finally:
            os.close(directory)
    return eligible
