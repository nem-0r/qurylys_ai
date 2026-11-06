"""Storage is required; retrieval outages degrade only that optional capability."""

from pathlib import Path
from unittest.mock import MagicMock, Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from qurylys.agents.model import ChatSettings
from qurylys.api import capabilities, main
from qurylys.core.config import Settings
from qurylys.retrieval.indexing import IndexSettings


@pytest.fixture(autouse=True)
def _fresh_storage_cache():
    capabilities.reset_storage_state_cache()
    yield
    capabilities.reset_storage_state_cache()


def _ready_root(tmp_path: Path) -> Path:
    for area in ("tmp", "originals", "derived"):
        (tmp_path / area).mkdir()
    return tmp_path


def test_storage_probes_only_tmp_and_removes_probes(tmp_path, monkeypatch):
    root = _ready_root(tmp_path)
    monkeypatch.setattr(capabilities, "get_settings", lambda: Settings(storage_root=root))
    original = root / "originals" / "committed.pdf"
    original.write_bytes(b"immutable synthetic original")
    original.chmod(0o400)
    before = {p: p.stat().st_mtime_ns for p in (root / "originals", root / "derived")}
    probed: list[str] = []
    real = capabilities.tempfile.NamedTemporaryFile

    def spy(*args, **kwargs):
        probed.append(str(kwargs["dir"]))
        return real(*args, **kwargs)

    monkeypatch.setattr(capabilities.tempfile, "NamedTemporaryFile", spy)
    assert capabilities.storage_state() == "ok"
    assert probed == [str(root / "tmp")]
    assert original.read_bytes() == b"immutable synthetic original"
    assert list(root.rglob(".health-*")) == []
    assert before == {p: p.stat().st_mtime_ns for p in (root / "originals", root / "derived")}


def test_missing_mount_is_a_failure_and_nothing_is_created(tmp_path, monkeypatch):
    root = tmp_path / "unmounted"
    monkeypatch.setattr(capabilities, "get_settings", lambda: Settings(storage_root=root))
    assert capabilities.storage_state() == "unavailable"
    assert not root.exists()
    root.mkdir()  # root present but tmp/ missing: still a failure, no mkdir
    capabilities.reset_storage_state_cache()
    assert capabilities.storage_state() == "unavailable"
    assert list(root.iterdir()) == []


def test_storage_state_is_cached_for_ten_seconds(tmp_path, monkeypatch):
    root = _ready_root(tmp_path)
    monkeypatch.setattr(capabilities, "get_settings", lambda: Settings(storage_root=root))
    now = [100.0]
    monkeypatch.setattr(capabilities.time, "monotonic", lambda: now[0])
    calls = {"n": 0}
    real = capabilities._probe_directory

    def counting(directory):
        calls["n"] += 1
        real(directory)

    monkeypatch.setattr(capabilities, "_probe_directory", counting)
    for _ in range(5):
        assert capabilities.storage_state() == "ok"
    assert calls["n"] == 1
    now[0] += 11
    assert capabilities.storage_state() == "ok"
    assert calls["n"] == 2


def test_readiness_does_not_walk_the_tree_per_hit(tmp_path, monkeypatch):
    import qurylys.storage.capacity as cap

    cap.reset_usage_cache()
    root = _ready_root(tmp_path)
    monkeypatch.setattr(capabilities, "get_settings", lambda: Settings(storage_root=root))
    walks = {"n": 0}
    real_walk = cap._walk
    monkeypatch.setattr(cap, "get_settings", lambda: Settings(storage_root=root))

    def counting(r):
        walks["n"] += 1
        return real_walk(r)

    monkeypatch.setattr(cap, "_walk", counting)
    for _ in range(3):
        capabilities.reset_storage_state_cache()  # defeat the 10 s cache: capacity cache must hold
        assert capabilities.storage_state() == "ok"
    assert walks["n"] == 1


@pytest.mark.parametrize("failure", ["write", "sync", "read", "remove"])
def test_storage_failures(tmp_path, monkeypatch, failure):
    root = _ready_root(tmp_path)
    monkeypatch.setattr(capabilities, "get_settings", lambda: Settings(storage_root=root))
    if failure == "sync":
        monkeypatch.setattr(capabilities.os, "fsync", Mock(side_effect=OSError))
    else:
        monkeypatch.setattr(capabilities.os, "fsync", Mock())
        probe = MagicMock()
        probe.__enter__.return_value = probe
        probe.read.return_value = b"wrong"
        if failure == "write":
            probe.write.side_effect = OSError
        elif failure == "remove":
            probe.read.return_value = b"qa\x00\n"
            probe.__exit__.side_effect = OSError
        monkeypatch.setattr(capabilities.tempfile, "NamedTemporaryFile", Mock(return_value=probe))
    assert capabilities.storage_state() == "unavailable"


@pytest.mark.parametrize(
    ("enabled", "chat_enabled", "status", "expected"),
    [
        (False, False, 200, "disabled"),
        (True, False, 200, "ok"),
        (False, True, 200, "ok"),
        (True, True, 200, "ok"),
        (True, True, 503, "unavailable"),
        (True, True, 302, "unavailable"),
        (True, False, None, "unavailable"),
    ],
)
def test_qdrant_dependency(monkeypatch, enabled, chat_enabled, status, expected):
    import qurylys.api.v1.chat as chat
    import qurylys.retrieval.indexing as indexing

    monkeypatch.setattr(
        indexing,
        "get_index_settings",
        lambda: IndexSettings.model_construct(enabled=enabled, qdrant_url="http://index:6333"),
    )
    monkeypatch.setattr(
        chat,
        "get_chat_settings",
        lambda: ChatSettings(
            provider="ollama" if chat_enabled else None,
            model_id="synthetic" if chat_enabled else None,
            qdrant_url="http://chat:6333",
        ),
    )
    monkeypatch.setattr(chat, "_embedder", Mock(side_effect=AssertionError("model touched")))
    seen = []

    def probe(request):
        seen.append(str(request.url))
        if status is None:
            raise httpx.ConnectTimeout("synthetic outage")
        return httpx.Response(status)

    real_client = httpx.Client

    def client(**kwargs):
        assert kwargs == dict(timeout=1.0, trust_env=False, follow_redirects=False)
        return real_client(**kwargs, transport=httpx.MockTransport(probe))

    monkeypatch.setattr(capabilities.httpx, "Client", client)
    assert capabilities.qdrant_state() == expected
    if expected == "disabled":
        assert seen == []
    elif expected == "ok":
        expected_urls = []
        if chat_enabled:
            expected_urls.append("http://chat:6333/readyz")
        if enabled:
            expected_urls.append("http://index:6333/readyz")
        assert seen == expected_urls


@pytest.mark.parametrize(
    ("storage", "qdrant", "code", "status"),
    [
        ("unavailable", "ok", 503, "degraded"),
        ("ok", "unavailable", 200, "degraded"),
        ("ok", "disabled", 200, "ok"),
        ("ok", "ok", 200, "ok"),
    ],
)
def test_readiness_contract(monkeypatch, storage, qdrant, code, status):
    monkeypatch.setattr(main, "database_state", lambda: "ok")
    monkeypatch.setattr(main, "_redis_ok", lambda: True)
    monkeypatch.setattr(main, "_warm_enabled", lambda: False)
    monkeypatch.setattr(main, "_worker_liveness", lambda: {"workers": "ok", "beat": "ok"})
    monkeypatch.setattr(main, "storage_state", lambda: storage)
    monkeypatch.setattr(main, "qdrant_state", lambda: qdrant)
    monkeypatch.setattr(main, "get_settings", lambda: Settings(health_require_workers=True))
    response = TestClient(main.app).get("/health/ready")
    assert response.status_code == code
    body = response.json()
    assert body["status"] == status and body["storage"] == storage and body["qdrant"] == qdrant


@pytest.mark.parametrize("phase", ["connect", "query", "ok", "error"])
def test_database_client_deadline_and_connection_cleanup(monkeypatch, phase):
    import asyncio

    import psycopg

    closed = []
    cancelled = []

    async def hang():
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    class Connection:
        async def execute(self, query):
            assert query == "SELECT 1"
            if phase == "query":
                try:
                    await hang()
                except asyncio.CancelledError:
                    assert closed, "close the socket before psycopg remote cancellation"
                    raise
            if phase == "error":
                raise psycopg.OperationalError("synthetic unavailable")

        async def close(self):
            closed.append(True)

    async def connect(*args, **kwargs):
        if phase == "connect":
            await hang()
        return Connection()

    monkeypatch.setattr(capabilities.psycopg.AsyncConnection, "connect", connect)
    assert asyncio.run(capabilities._database_check(0.02)) == (
        "ok" if phase == "ok" else "unavailable"
    )
    assert closed == ([] if phase == "connect" else [True])
    assert cancelled == ([True] if phase in ("connect", "query") else [])


@pytest.mark.parametrize("phase", ["connect", "query"])
def test_database_deadline_against_real_silent_tcp_peer(monkeypatch, phase):
    import asyncio
    import socket
    import struct
    import threading
    import time

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(1)
    stop = threading.Event()

    query_started = threading.Event()

    def silent_peer():
        with listener.accept()[0] as peer:
            peer.settimeout(1)
            if phase == "query":

                def read_exact(size):
                    data = b""
                    while len(data) < size:
                        part = peer.recv(size - len(data))
                        if not part:
                            raise EOFError("client closed startup")
                        data += part
                    return data

                size = struct.unpack("!I", read_exact(4))[0]
                read_exact(size - 4)  # startup packet, SSL disabled below
                # A minimal PostgreSQL startup reply; then stop answering queries.
                peer.sendall(
                    b"R"
                    + struct.pack("!II", 8, 0)
                    + b"S"
                    + struct.pack("!I", 24)
                    + b"server_version\x0017.0\x00"
                    + b"K"
                    + struct.pack("!III", 12, 1, 1)
                    + b"Z"
                    + struct.pack("!I", 5)
                    + b"I"
                )
                if peer.recv(8192):
                    query_started.set()
            stop.wait(1)

    thread = threading.Thread(target=silent_peer, daemon=True)
    thread.start()
    url = f"postgresql+psycopg://synthetic@127.0.0.1:{listener.getsockname()[1]}/synthetic?sslmode=disable"
    monkeypatch.setattr(capabilities, "get_settings", lambda: Settings(database_url=url))
    try:
        started = time.monotonic()
        assert asyncio.run(capabilities._database_check(0.1)) == "unavailable"
        assert time.monotonic() - started < 1
        if phase == "query":
            assert query_started.is_set(), "peer must stall after established connection"
    finally:
        stop.set()
        listener.close()
        thread.join(timeout=2)
        assert not thread.is_alive()
