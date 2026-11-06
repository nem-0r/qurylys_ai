"""Storage contract. Keys are server-generated ("{project_id}/{document_id}/original.pdf"),
never user filenames. Originals and derived files live in separate areas."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Literal, Protocol

Area = Literal["originals", "derived"]


class StorageError(Exception):
    """Storage failed (disk full, permissions...)."""


class InvalidStorageKey(StorageError):
    """Key is absolute, contains '..', empty segments, backslashes or NUL."""


class ObjectExists(StorageError):
    """Originals are immutable: refusing to overwrite."""


class ObjectTooLarge(StorageError):
    """Stream exceeded max_bytes; nothing was stored."""


@dataclass(frozen=True)
class StagedObject:
    """A fully written, hashed temp file that is not yet visible under any key."""

    path: Path
    sha256: str
    size_bytes: int
    lease: BinaryIO | None = field(default=None, compare=False, repr=False)


class Storage(Protocol):
    def stage(self, chunks: Iterable[bytes], *, max_bytes: int) -> StagedObject: ...
    def promote(self, staged: StagedObject, area: Area, key: str) -> None: ...
    def discard(self, staged: StagedObject) -> None: ...
    def open(self, area: Area, key: str) -> BinaryIO: ...
    def local_path(self, area: Area, key: str) -> Path: ...
    def exists(self, area: Area, key: str) -> bool: ...
    def delete(self, area: Area, key: str) -> None: ...
