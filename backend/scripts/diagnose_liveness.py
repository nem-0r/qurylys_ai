"""Read-only, bounded control-queue diagnostic. Never prints message bodies or credentials."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from typing import Any, Protocol

PRIORITIES = (0, 3, 6, 9)  # Kombu Redis transport defaults
SAMPLE_SIZE = 5


class RedisReader(Protocol):
    def llen(self, key: str) -> Any: ...
    def lrange(self, key: str, start: int, end: int) -> Any: ...
    def ttl(self, key: str) -> Any: ...


class WorkerReader(Protocol):
    def scan(self, cursor: int, match: str, count: int) -> Any: ...
    def get(self, key: bytes) -> Any: ...


def worker_topology(client: WorkerReader) -> dict[str, Any]:
    """Bound both SCAN calls and GETs; report counts only, never worker identities.

    SCAN COUNT is a hint, so slice even an oversized reply. Expired keys and
    malformed payloads are not proof of an active worker. Concurrent reads can
    miss workers; this describes observed registration, not process isolation.
    """
    result: dict[str, Any] = dict(
        dedicated_control=0, shared_control=0, other=0, invalid_or_expired=0, truncated=False
    )
    cursor = 0
    seen: set[bytes] = set()
    for _ in range(4):
        cursor, keys = client.scan(cursor=cursor, match="qurylys:heartbeat:worker:*", count=32)
        for key in keys:
            if key in seen:
                continue
            if len(seen) >= 32:
                result["truncated"] = True
                return result
            seen.add(key)
            try:
                data = json.loads(client.get(key))
                queues = data["queues"]
                if (
                    not isinstance(queues, list)
                    or not queues
                    or any(not isinstance(queue, str) for queue in queues)
                ):
                    raise ValueError
                category = (
                    "dedicated_control"
                    if set(queues) == {"control"}
                    else "shared_control"
                    if "control" in queues
                    else "other"
                )
                result[category] += 1
            except (ValueError, TypeError, KeyError):
                result["invalid_or_expired"] += 1
        if cursor == 0:
            return result
    result["truncated"] = True
    return result


def snapshot(client: RedisReader, now: datetime) -> dict[str, Any]:
    """Only TTL/LLEN/LRANGE; tail samples are the oldest Redis LPUSH/RPOP messages.

    Counts and samples are separate reads, not an atomic snapshot. Custom priority steps,
    key prefixes and broker transports are deliberately outside this diagnostic's scope.
    """
    beat_ttl = client.ttl("qurylys:heartbeat:beat")
    queues: list[dict[str, Any]] = []
    for priority in PRIORITIES:
        key = "control" if priority == 0 else f"control\x06\x16{priority}"
        depth = client.llen(key)
        samples = client.lrange(key, -SAMPLE_SIZE, -1) if depth else []
        heartbeats: list[dict[str, Any]] = []
        malformed = 0
        for raw in samples:
            try:
                message = json.loads(raw)
                headers = message["headers"]
                if not isinstance(headers, dict):
                    raise TypeError
            except (ValueError, TypeError, KeyError):
                malformed += 1
                continue
            if headers.get("task") != "qurylys.heartbeat":
                continue
            try:
                expires = datetime.fromisoformat(headers["expires"])
                if expires.utcoffset() is None:
                    raise ValueError
                seconds = (now - expires).total_seconds()
                heartbeats.append(
                    {"expired": seconds >= 0, "seconds_past_expiry": round(seconds, 1)}
                )
            except (ValueError, TypeError, KeyError, OverflowError):
                heartbeats.append({"expiry": "unknown"})
        queues.append(
            {
                "priority": priority,
                "depth": depth,
                "oldest_sample_count": len(samples),
                "malformed_sample_count": malformed,
                "heartbeat_samples": heartbeats,
            }
        )
    return {
        "observed_at": now.isoformat(),
        "beat_key_present": beat_ttl != -2,
        "beat_ttl_s": beat_ttl,
        "control": queues,
        "scope": "non_atomic_oldest_samples_default_redis_priorities_no_key_prefix",
    }


def main() -> int:
    import redis

    from qurylys.core.config import get_settings

    client = None
    try:
        client = redis.Redis.from_url(
            get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2
        )
        result = snapshot(client, datetime.now(UTC))
        result["worker_topology"] = worker_topology(client)
        print(json.dumps(result))
        return 0
    except Exception:
        # Connection/configuration exceptions can include a broker URL with credentials.
        print("Liveness diagnostic unavailable; check local Redis/configuration.", file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
