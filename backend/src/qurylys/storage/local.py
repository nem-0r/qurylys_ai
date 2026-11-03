"""Local filesystem storage: streaming sha256, atomic write, immutable originals."""

import contextlib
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


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._tmp = self._root / "tmp"
        self._tmp.mkdir(parents=True, exist_ok=True)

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
        digest = hashlib.sha256()
        size = 0
        tmp_path: str | None = None
        try:
            try:
                fd, tmp_path = tempfile.mkstemp(dir=self._tmp, suffix=".part")
            except OSError as exc:
                raise StorageError(str(exc)) from exc
            with os.fdopen(fd, "wb") as out:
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
            staged = StagedObject(Path(tmp_path), digest.hexdigest(), size)
            tmp_path = None
            return staged
        finally:
            if tmp_path is not None:
                with contextlib.suppress(OSError):
                    os.unlink(tmp_path)

    def promote(self, staged: StagedObject, area: Area, key: str) -> None:
        """Atomically move a staged file to its final key (originals become read-only)."""
        path = self._resolve(area, key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if area == "originals":
                os.chmod(staged.path, 0o444)
                try:  # link() fails if the target exists: no overwrite, even under a race
                    os.link(staged.path, path)
                except FileExistsError as exc:
                    raise ObjectExists(key) from exc
                os.unlink(staged.path)
            else:
                os.replace(staged.path, path)
        except OSError as exc:
            raise StorageError(str(exc)) from exc

    def discard(self, staged: StagedObject) -> None:
        with contextlib.suppress(FileNotFoundError):
            staged.path.unlink()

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
