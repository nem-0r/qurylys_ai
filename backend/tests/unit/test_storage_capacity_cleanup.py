import os
import time
from pathlib import Path

import pytest

from qurylys.core.config import get_settings
from qurylys.storage import LocalStorage, StorageError
from qurylys.storage.cleanup import cleanup_staging


def test_capacity_rejects_before_consuming_stream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "storage_max_bytes", 3)
    storage = LocalStorage(tmp_path)

    def chunks():
        pytest.fail("stream must not be consumed")
        yield b"x"

    with pytest.raises(StorageError, match="capacity"):
        storage.stage(chunks(), max_bytes=4)
    assert not list((tmp_path / "tmp").iterdir())


def test_cleanup_lease_references_and_immutable_areas(tmp_path: Path):
    storage = LocalStorage(tmp_path)
    active = storage.stage([b"active"], max_bytes=6)
    old = time.time() - 172800
    os.utime(active.path, (old, old))
    abandoned = tmp_path / "tmp" / "upload-abcdefgh.part"
    abandoned.write_bytes(b"abandoned")
    os.utime(abandoned, (old, old))
    referenced = tmp_path / "tmp" / "upload-12345678.part"
    referenced.write_bytes(b"reference")
    os.utime(referenced, (old, old))
    original = storage.stage([b"original"], max_bytes=8)
    storage.promote(original, "originals", "project/original.pdf")
    audit = storage.stage([b"raw audit"], max_bytes=9)
    storage.promote(audit, "derived", "raw.json")
    link = tmp_path / "tmp" / "upload-ijklmnop.part"
    link.symlink_to(storage.local_path("originals", "project/original.pdf"))

    def references():
        return ["tmp/" + referenced.name]

    assert cleanup_staging(tmp_path, references) == [abandoned.name]
    assert abandoned.exists()
    assert cleanup_staging(tmp_path, references, dry_run=False) == [abandoned.name]
    assert active.path.read_bytes() == b"active"
    assert referenced.exists() and link.is_symlink()
    assert storage.open("originals", "project/original.pdf").read() == b"original"
    assert storage.open("derived", "raw.json").read() == b"raw audit"
    # Simulate process death releasing its OS lease, without deleting the staged file.
    assert active.lease is not None
    active.lease.close()
    assert cleanup_staging(tmp_path, references, dry_run=False) == [active.path.name]


def test_reference_failure_fails_closed(tmp_path: Path):
    LocalStorage(tmp_path)
    staged = tmp_path / "tmp" / "upload-abcdefgh.part"
    staged.write_bytes(b"x")

    def failed():
        raise RuntimeError("database unavailable")

    with pytest.raises(RuntimeError):
        cleanup_staging(tmp_path, failed, grace_seconds=0, dry_run=False)
    assert staged.exists()


def test_free_space_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from types import SimpleNamespace

    import qurylys.storage.capacity as module

    storage = LocalStorage(tmp_path)
    monkeypatch.setattr(get_settings(), "storage_min_free_bytes", 100)
    monkeypatch.setattr(module.shutil, "disk_usage", lambda _: SimpleNamespace(free=101))
    with pytest.raises(StorageError, match="threshold"):
        storage.stage([b"xx"], max_bytes=2)
    monkeypatch.setattr(module.shutil, "disk_usage", lambda _: SimpleNamespace(free=99))
    with pytest.raises(StorageError, match="threshold"):
        storage.check_capacity()
