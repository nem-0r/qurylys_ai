"""Local filesystem storage: streaming sha256, atomic write, immutable originals."""

import contextlib
import fcntl
import hashlib
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO

from qurylys.storage.base import (
    Area,
    InvalidStorageKey,
    ObjectExists,
    ObjectTooLarge,
    StagedObject,
    StorageError,
)
from qurylys.storage.capacity import (
    adjust_usage,
    admit,
    invalidate_usage,
    refresh_usage,
    staging_lock,
)


def _private_dirs(stop: Path, leaf: Path) -> None:
    """Create `leaf` and every missing parent down from `stop` as 0700, and tighten `stop`.

    Storage holds contracts: only the service's OS user may traverse it (finding #21).
    """
    stop.mkdir(parents=True, exist_ok=True)
    os.chmod(stop, 0o700)
    rel = leaf.relative_to(stop)
    cur = stop
    for part in rel.parts:
        cur = cur / part
        cur.mkdir(mode=0o700, exist_ok=True)
        os.chmod(cur, 0o700)


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._tmp = self._root / "tmp"
        _private_dirs(self._root, self._tmp)

    def check_capacity(self, additional: int = 0) -> None:
        admit(self._root, additional)

    def _resolve(self, area: Area, key: str) -> Path:
        if area not in ("originals", "derived"):
            raise InvalidStorageKey(area)
        if not key or "\x00" in key or "\\" in key or key.startswith("/"):
            raise InvalidStorageKey(key)
        if any(p in ("", ".", "..") for p in key.split("/")):
            raise InvalidStorageKey(key)
        base = self._root / area
        path = (base / key).resolve()
        if not path.is_relative_to(base.resolve()):  # defends against symlink escapes
            raise InvalidStorageKey(key)
        return path

    def stage(self, chunks: Iterable[bytes], *, max_bytes: int) -> StagedObject:
        # The (possibly slow) usage walk happens here, outside the global staging lock.
        try:
            refresh_usage(self._root)
        except OSError as exc:
            raise StorageError("storage capacity unavailable") from exc
        with staging_lock(self._root):
            admit(self._root, max_bytes, locked=True)  # cached usage; never walks
            staged = self._stage(chunks, max_bytes=max_bytes)
            adjust_usage(self._root, staged.size_bytes)  # visible to the next admission at once
            return staged

    def _stage(self, chunks: Iterable[bytes], *, max_bytes: int) -> StagedObject:
        digest = hashlib.sha256()
        size = 0
        tmp_path: str | None = None
        lease: BinaryIO | None = None
        fd: int | None = None
        try:
            try:
                fd, tmp_path = tempfile.mkstemp(dir=self._tmp, prefix="upload-", suffix=".part")
            except OSError as exc:
                raise StorageError(str(exc)) from exc
            lease = os.fdopen(os.dup(fd), "rb")
            fcntl.flock(lease.fileno(), fcntl.LOCK_EX)
            out_file = os.fdopen(fd, "wb")
            fd = None  # now owned (and closed) by out_file
            with out_file as out:
                for chunk in chunks:  # errors from the source stream propagate unchanged
                    size += len(chunk)
                    if size > max_bytes:
                        raise ObjectTooLarge(f"more than {max_bytes} bytes")
                    digest.update(chunk)
                    try:
                        out.write(chunk)
                    except OSError as exc:
                        raise StorageError(str(exc)) from exc
                try:
                    out.flush()
                    os.fsync(out.fileno())
                except OSError as exc:
                    raise StorageError(str(exc)) from exc
            staged = StagedObject(Path(tmp_path), digest.hexdigest(), size, lease)
            tmp_path = None
            return staged
        finally:
            if fd is not None:  # dup()/fdopen()/flock() failed before the file object took it
                with contextlib.suppress(OSError):
                    os.close(fd)
            if tmp_path is not None:
                if lease is not None:
                    lease.close()
                with contextlib.suppress(OSError):
                    os.unlink(tmp_path)

    def promote(self, staged: StagedObject, area: Area, key: str) -> None:
        """Atomically move a staged file to its final key (originals become read-only)."""
        path = self._resolve(area, key)
        try:
            _private_dirs(self._root, path.parent)
            if area == "originals":
                os.chmod(staged.path, 0o400)  # read-only AND owner-only
                try:  # link() fails if the target exists: no overwrite, even under a race
                    os.link(staged.path, path)
                except FileExistsError as exc:
                    raise ObjectExists(key) from exc
                os.unlink(staged.path)
            else:
                os.chmod(staged.path, 0o600)
                os.replace(staged.path, path)
            if staged.lease is not None:
                staged.lease.close()
        except OSError as exc:
            raise StorageError(str(exc)) from exc

    def discard(self, staged: StagedObject) -> None:
        try:
            try:
                staged.path.unlink()
                adjust_usage(self._root, -staged.size_bytes)
            except FileNotFoundError:
                pass
        finally:
            if staged.lease is not None:
                staged.lease.close()

    def open(self, area: Area, key: str) -> BinaryIO:
        return self._resolve(area, key).open("rb")

    def local_path(self, area: Area, key: str) -> Path:
        return self._resolve(area, key)

    def exists(self, area: Area, key: str) -> bool:
        return self._resolve(area, key).is_file()

    def delete(self, area: Area, key: str) -> None:
        """Compensating cleanup only; never used on committed originals."""
        with contextlib.suppress(FileNotFoundError):
            self._resolve(area, key).unlink()
        invalidate_usage(self._root)
