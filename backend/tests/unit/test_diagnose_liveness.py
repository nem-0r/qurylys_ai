"""Operational evidence must be bounded, read-only and exclude arbitrary broker payloads."""

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/diagnose_liveness.py"
spec = importlib.util.spec_from_file_location("diagnose_liveness", SCRIPT)
assert spec and spec.loader
diagnostic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostic)


class ReadOnlyRedis:
    def __init__(self, samples: list[bytes], ttl: int = -2):
        self.samples = samples
        self.key_ttl = ttl
        self.calls: list[tuple[Any, ...]] = []

    def ttl(self, key: str) -> int:
        self.calls.append(("ttl", key))
        return self.key_ttl

    def llen(self, key: str) -> int:
        self.calls.append(("llen", key))
        return 100000 if key == "control" else 0

    def lrange(self, key: str, start: int, end: int) -> list[bytes]:
        self.calls.append(("lrange", key, start, end))
        assert (start, end) == (-5, -1)
        return self.samples


def message(expiry: Any, task: str = "qurylys.heartbeat") -> bytes:
    return json.dumps(
        {
            "headers": {"task": task, "expires": expiry, "argsrepr": "PRIVATE-ARGS"},
            "body": "PRIVATE-DOCUMENT",
            "properties": {"reply_to": "PRIVATE-SECRET"},
        }
    ).encode()


def test_expired_and_live_messages_without_payload_disclosure_or_queue_mutation() -> None:
    client = ReadOnlyRedis(
        [
            message("2026-11-12T02:00:00+00:00"),
            message("2026-11-12T07:02:00+05:00"),
            message("2026-11-12T02:01:00+00:00"),
            message("not-a-date", task="PRIVATE-TASK-NAME"),
        ]
    )
    result = diagnostic.snapshot(client, datetime(2026, 11, 12, 2, 1, tzinfo=UTC))
    assert result["beat_key_present"] is False
    assert result["control"][0]["depth"] == 100000
    assert result["control"][0]["heartbeat_samples"] == [
        {"expired": True, "seconds_past_expiry": 60.0},
        {"expired": False, "seconds_past_expiry": -60.0},
        {"expired": True, "seconds_past_expiry": 0.0},
    ]
    assert "PRIVATE" not in json.dumps(result)
    assert len(client.calls) == 6  # four fixed priority counts, one bounded sample, one TTL
    assert client.calls[-1] == ("llen", "control\x06\x169")


def test_malformed_and_unknown_expiry_are_reported_without_raw_values() -> None:
    client = ReadOnlyRedis(
        [b"PRIVATE-not-json", b"[]", message(None), message("2026-11-12T02:00:00")],
        ttl=42,
    )
    result = diagnostic.snapshot(client, datetime(2026, 11, 12, tzinfo=UTC))
    assert result["beat_key_present"] is True
    assert result["beat_ttl_s"] == 42
    assert result["control"][0]["malformed_sample_count"] == 2
    assert result["control"][0]["heartbeat_samples"] == [{"expiry": "unknown"}] * 2
    assert "PRIVATE" not in json.dumps(result)


def test_cli_connection_failure_does_not_disclose_broker_credentials(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import redis

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("redis://PRIVATE-SECRET@localhost:6379/0")

    monkeypatch.setattr(redis.Redis, "from_url", refuse)
    assert diagnostic.main() == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == "Liveness diagnostic unavailable; check local Redis/configuration.\n"


class WorkerRedis:
    def __init__(self, payloads: list[bytes], cursor: int = 0):
        self.payloads = payloads
        self.cursor = cursor
        self.reads = 0

    def scan(self, cursor: int, match: str, count: int) -> tuple[int, list[bytes]]:
        assert match == "qurylys:heartbeat:worker:*"
        return self.cursor, [str(i).encode() for i in range(len(self.payloads))]

    def get(self, key: bytes) -> bytes:
        self.reads += 1
        return self.payloads[int(key)]


def test_topology_distinguishes_shared_and_dedicated_without_exposing_identity() -> None:
    client = WorkerRedis(
        [
            json.dumps({"host": "PRIVATE", "queues": ["control", "pipeline", "index"]}).encode(),
            json.dumps({"queues": ["control"]}).encode(),
            json.dumps({"queues": ["research"]}).encode(),
            b"null",
            b"{",
            json.dumps({"queues": "control"}).encode(),
        ]
    )
    result = diagnostic.worker_topology(client)
    assert result == {
        "dedicated_control": 1,
        "shared_control": 1,
        "other": 1,
        "invalid_or_expired": 3,
        "truncated": False,
    }
    assert "PRIVATE" not in json.dumps(result)


def test_topology_bounds_redis_reads_and_does_not_claim_complete_scan() -> None:
    client = WorkerRedis([b'{"queues":["control"]}'] * 1000, cursor=1)
    result = diagnostic.worker_topology(client)
    assert client.reads == 32
    assert result["dedicated_control"] == 32
    assert result["truncated"] is True


def test_topology_stops_after_four_scan_calls_even_with_no_keys() -> None:
    class SparseRedis(WorkerRedis):
        scans = 0

        def scan(self, cursor: int, match: str, count: int) -> tuple[int, list[bytes]]:
            self.scans += 1
            return 99, []

    client = SparseRedis([])
    result = diagnostic.worker_topology(client)
    assert client.scans == 4
    assert client.reads == 0
    assert result["truncated"] is True


def test_topology_deduplicates_scan_keys_and_tolerates_expiry_between_reads() -> None:
    class ExpiringRedis(WorkerRedis):
        scans = 0

        def scan(self, cursor: int, match: str, count: int) -> tuple[int, list[bytes]]:
            self.scans += 1
            return (1 if self.scans == 1 else 0), [b"0", b"0"]

        def get(self, key: bytes) -> None:
            self.reads += 1
            return None

    client = ExpiringRedis([])
    result = diagnostic.worker_topology(client)
    assert client.reads == 1
    assert result["invalid_or_expired"] == 1
    assert result["truncated"] is False
