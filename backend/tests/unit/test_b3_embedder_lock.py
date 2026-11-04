"""B3 #16: concurrent cold start loads E5 exactly once."""

import threading
import time
from typing import Any

import pytest

from qurylys.retrieval.embedder import E5Embedder


def test_concurrent_load_builds_the_model_once(monkeypatch: pytest.MonkeyPatch) -> None:
    emb = E5Embedder()
    built: list[int] = []
    gate = threading.Barrier(8)

    def slow_build() -> Any:
        built.append(1)
        time.sleep(0.2)  # wide race window
        return object()

    monkeypatch.setattr(emb, "_build_model", slow_build)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            gate.wait()
            emb.load()
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(built) == 1
    assert emb.state == "ready" and emb.is_loaded


def test_failed_load_is_retryable_and_reports_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    emb = E5Embedder()
    calls = {"n": 0}

    def flaky() -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("boom")
        return object()

    monkeypatch.setattr(emb, "_build_model", flaky)
    with pytest.raises(OSError):
        emb.load()
    assert emb.state == "failed"
    emb.load()
    assert emb.state == "ready" and calls["n"] == 2
