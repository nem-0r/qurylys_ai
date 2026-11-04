"""Cross-process metric store in Redis (best effort).

Celery workers and beat are separate processes from the API, so their counters cannot live in the
API's Prometheus registry. Workers add to one Redis hash (``HINCRBY``); the API's ``/metrics``
collector (api/metrics.py) reads it at scrape time. Every function swallows errors: telemetry must
never fail a task.
"""

from __future__ import annotations

import time
from typing import Any

import redis

from qurylys.core.config import get_settings

HASH = "qurylys:metrics"
SEP = "|"
DURATION_BUCKETS = (0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600, 1200, 1800)


def _client() -> redis.Redis:
    return redis.Redis.from_url(
        get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1
    )


def encode(name: str, labels: dict[str, str]) -> str:
    return SEP.join([name, *(f"{k}={v}" for k, v in sorted(labels.items()))])


def decode(field: str) -> tuple[str, dict[str, str]]:
    name, *rest = field.split(SEP)
    return name, dict(p.split("=", 1) for p in rest if "=" in p)


def incr(name: str, labels: dict[str, str] | None = None, by: float = 1) -> None:
    try:
        c = _client()
        try:
            c.hincrbyfloat(HASH, encode(name, labels or {}), by)
        finally:
            c.close()
    except Exception:
        pass


def observe(name: str, seconds: float, labels: dict[str, str] | None = None) -> None:
    """Record into a Redis-backed histogram: ``<name>_bucket|le=..``, ``_sum`` and ``_count``."""
    base = labels or {}
    try:
        c = _client()
        try:
            pipe = c.pipeline()
            for le in DURATION_BUCKETS:
                if seconds <= le:
                    pipe.hincrbyfloat(HASH, encode(f"{name}_bucket", {**base, "le": str(le)}), 1)
            pipe.hincrbyfloat(HASH, encode(f"{name}_bucket", {**base, "le": "+Inf"}), 1)
            pipe.hincrbyfloat(HASH, encode(f"{name}_sum", base), seconds)
            pipe.hincrbyfloat(HASH, encode(f"{name}_count", base), 1)
            pipe.execute()
        finally:
            c.close()
    except Exception:
        pass


def set_timestamp(name: str, labels: dict[str, str] | None = None) -> None:
    try:
        c = _client()
        try:
            c.hset(HASH, encode(name, labels or {}), time.time())
        finally:
            c.close()
    except Exception:
        pass


def read_all(client: redis.Redis) -> dict[str, float]:
    raw: dict[Any, Any] = client.hgetall(HASH)
    out: dict[str, float] = {}
    for k, v in raw.items():
        try:
            out[k.decode() if isinstance(k, bytes) else str(k)] = float(v)
        except (TypeError, ValueError):
            continue
    return out
