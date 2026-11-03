import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest

from qurylys.storage import (
    InvalidStorageKey,
    LocalStorage,
    ObjectExists,
    ObjectTooLarge,
    StorageError,
)

KEY = "p1/d1/original.pdf"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "root"


@pytest.fixture
def storage(root: Path) -> LocalStorage:
    return LocalStorage(root)


def tmp_files(root: Path) -> list[Path]:
    return list((root / "tmp").iterdir())


def test_stage_computes_sha256_and_size_streaming(storage: LocalStorage) -> None:
    parts = [b"%PDF-", b"x" * 1000, b"y" * 10]
    staged = storage.stage(iter(parts), max_bytes=10_000)
    data = b"".join(parts)
    assert staged.sha256 == hashlib.sha256(data).hexdigest()
    assert staged.size_bytes == len(data)
    storage.promote(staged, "originals", KEY)
    with storage.open("originals", KEY) as fh:
        assert fh.read() == data
    assert not staged.path.exists()


def test_original_is_immutable_and_read_only(storage: LocalStorage) -> None:
    storage.promote(storage.stage([b"one"], max_bytes=100), "originals", KEY)
    second = storage.stage([b"two"], max_bytes=100)
    with pytest.raises(ObjectExists):
        storage.promote(second, "originals", KEY)
    with storage.open("originals", KEY) as fh:
        assert fh.read() == b"one"
    assert (storage.local_path("originals", KEY).stat().st_mode & 0o222) == 0
    storage.discard(second)


def test_derived_is_separate_and_can_be_overwritten(storage: LocalStorage) -> None:
    key = "p1/d1/page-1.png"
    storage.promote(storage.stage([b"one"], max_bytes=100), "derived", key)
    storage.promote(storage.stage([b"two"], max_bytes=100), "derived", key)
    with storage.open("derived", key) as fh:
        assert fh.read() == b"two"
    assert not storage.exists("originals", key)


def test_too_large_leaves_no_files(storage: LocalStorage, root: Path) -> None:
    with pytest.raises(ObjectTooLarge):
        storage.stage((b"a" * 60 for _ in range(3)), max_bytes=100)
    assert tmp_files(root) == []


def test_failing_stream_leaves_no_files(storage: LocalStorage, root: Path) -> None:
    def boom() -> Iterator[bytes]:
        yield b"abc"
        raise ConnectionError("client disconnected")

    with pytest.raises(ConnectionError):
        storage.stage(boom(), max_bytes=100)
    assert tmp_files(root) == []


def test_discard_removes_staged_file(storage: LocalStorage, root: Path) -> None:
    staged = storage.stage([b"x"], max_bytes=10)
    storage.discard(staged)
    storage.discard(staged)
    assert tmp_files(root) == []


@pytest.mark.parametrize(
    "key",
    [
        "../etc/passwd",
        "p1/../../etc/passwd",
        "a/../../../x",
        "/abs/path",
        "p1//x",
        "p1/./x",
        "p1\\x",
        "p1/x\x00",
        "",
        "..",
    ],
)
def test_path_traversal_and_bad_keys_rejected(storage: LocalStorage, key: str) -> None:
    staged = storage.stage([b"x"], max_bytes=10)
    with pytest.raises(InvalidStorageKey):
        storage.promote(staged, "originals", key)
    with pytest.raises(InvalidStorageKey):
        storage.local_path("originals", key)
    storage.discard(staged)


def test_unknown_area_rejected(storage: LocalStorage) -> None:
    with pytest.raises(InvalidStorageKey):
        storage.local_path("tmp", "x/y")  # type: ignore[arg-type]


def test_symlink_escape_rejected(storage: LocalStorage, root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "originals").mkdir()
    (root / "originals" / "evil").symlink_to(outside)
    staged = storage.stage([b"x"], max_bytes=10)
    with pytest.raises(InvalidStorageKey):
        storage.promote(staged, "originals", "evil/x.pdf")
    assert list(outside.iterdir()) == []
    storage.discard(staged)


def test_delete_is_idempotent(storage: LocalStorage) -> None:
    storage.promote(storage.stage([b"x"], max_bytes=10), "originals", KEY)
    storage.delete("originals", KEY)
    storage.delete("originals", KEY)
    assert not storage.exists("originals", KEY)


def test_promote_failure_is_storage_error(storage: LocalStorage, root: Path) -> None:
    (root / "originals").mkdir()
    (root / "originals" / "p1").write_text("a file where a directory is needed")
    staged = storage.stage([b"x"], max_bytes=10)
    with pytest.raises(StorageError):
        storage.promote(staged, "originals", KEY)
    storage.discard(staged)
