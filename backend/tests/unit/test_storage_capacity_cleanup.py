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


def _count_walks(monkeypatch: pytest.MonkeyPatch):
    import qurylys.storage.capacity as module

    calls = {"n": 0}
    real = module._walk

    def counting(root):
        calls["n"] += 1
        return real(root)

    monkeypatch.setattr(module, "_walk", counting)
    return calls


def test_no_tree_walk_per_upload_within_ttl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from qurylys.storage.capacity import capacity, reset_usage_cache

    reset_usage_cache()
    monkeypatch.setattr(get_settings(), "storage_usage_ttl_s", 60.0)
    monkeypatch.setattr(get_settings(), "storage_max_bytes", 100)
    storage = LocalStorage(tmp_path)
    calls = _count_walks(monkeypatch)
    for _ in range(5):
        storage.stage([b"x" * 10], max_bytes=10)
        capacity(tmp_path)  # readiness / metrics hits
        storage.check_capacity()
    assert calls["n"] == 1
    # Same-process writes are still counted immediately although nothing was re-walked.
    assert capacity(tmp_path).used_bytes == 50
    for _ in range(5):
        storage.stage([b"x" * 10], max_bytes=10)
    with pytest.raises(StorageError, match="threshold"):
        storage.stage([b"x"], max_bytes=1)
    assert calls["n"] == 1


def test_walk_again_after_ttl_and_after_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import qurylys.storage.capacity as module

    module.reset_usage_cache()
    monkeypatch.setattr(get_settings(), "storage_usage_ttl_s", 60.0)
    storage = LocalStorage(tmp_path)
    calls = _count_walks(monkeypatch)
    now = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    storage.stage([b"abc"], max_bytes=3)
    (tmp_path / "originals").mkdir(exist_ok=True)
    (tmp_path / "originals" / "other-process.bin").write_bytes(b"12345")  # unseen drift
    assert module.capacity(tmp_path).used_bytes == 3 and calls["n"] == 1
    now[0] += 61
    assert module.capacity(tmp_path).used_bytes == 8 and calls["n"] == 2
    storage.delete("originals", "other-process.bin")  # invalidates
    assert module.capacity(tmp_path).used_bytes == 3 and calls["n"] == 3


def test_concurrent_stage_never_walks_under_lock_and_is_not_blocked_by_walk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import threading

    import qurylys.storage.capacity as module

    module.reset_usage_cache()
    monkeypatch.setattr(get_settings(), "storage_usage_ttl_s", 60.0)
    monkeypatch.setattr(get_settings(), "storage_max_bytes", 40)
    storage = LocalStorage(tmp_path)
    held = {"lock": False}
    real_lock = module.staging_lock
    walked_under_lock: list[bool] = []
    real_walk = module._walk

    def spying_walk(root):
        walked_under_lock.append(held["lock"])
        return real_walk(root)

    monkeypatch.setattr(module, "_walk", spying_walk)
    import qurylys.storage.local as local_module

    class Spy:
        def __init__(self, root):
            self.cm = real_lock(root)

        def __enter__(self):
            self.cm.__enter__()
            held["lock"] = True

        def __exit__(self, *exc):
            held["lock"] = False
            return self.cm.__exit__(*exc)

    monkeypatch.setattr(local_module, "staging_lock", Spy)
    results: list[str] = []

    def upload() -> None:
        try:
            storage.stage([b"x" * 10], max_bytes=10)
            results.append("ok")
        except StorageError:
            results.append("rejected")

    threads = [threading.Thread(target=upload) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not any(t.is_alive() for t in threads)
    assert walked_under_lock and not any(walked_under_lock)
    # The cap (40 bytes) holds exactly under contention: no over-admission.
    assert results.count("ok") == 4 and results.count("rejected") == 4
    assert len(list((tmp_path / "tmp").glob("upload-*"))) == 4


@pytest.mark.parametrize("failing", ["fdopen", "flock"])
def test_stage_does_not_leak_descriptor_when_setup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failing: str
):
    import qurylys.storage.local as local_module

    storage = LocalStorage(tmp_path)
    fds = os.listdir("/dev/fd")
    if failing == "fdopen":
        monkeypatch.setattr(local_module.os, "dup", lambda _fd: (_ for _ in ()).throw(OSError()))
    else:
        real_flock = local_module.fcntl.flock
        calls = {"n": 0}

        def flaky(fd, op):
            calls["n"] += 1
            if calls["n"] % 2 == 0:  # 1st = staging lock, 2nd = the staged file's lease
                raise OSError("flock failed")
            return real_flock(fd, op)

        monkeypatch.setattr(local_module.fcntl, "flock", flaky)
    for _ in range(3):
        with pytest.raises(OSError):
            storage.stage([b"x"], max_bytes=1)
    monkeypatch.undo()
    assert len(os.listdir("/dev/fd")) <= len(fds) + 1  # listdir's own descriptor
    assert not list((tmp_path / "tmp").iterdir())
