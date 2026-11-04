"""Worker / beat liveness through Redis keys with a TTL (finding #22).

* Each worker process runs a daemon thread (started on ``worker_ready``) that rewrites
  ``qurylys:heartbeat:worker:<hostname>`` every few seconds. A thread, not a Celery task: a solo
  worker is busy for minutes inside one OCR/LLM task and must still count as alive.
* Beat is proven end-to-end by the ``qurylys.heartbeat`` task it schedules on the ``control`` queue
  (beat -> broker -> control worker -> Redis key ``qurylys:heartbeat:beat``).

Everything here is best effort and never raises into the caller.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from collections.abc import Iterable
from typing import Any

import redis

from qurylys.core.config import get_settings

PREFIX = "qurylys:heartbeat"
BEAT_KEY = f"{PREFIX}:beat"
WORKER_PREFIX = f"{PREFIX}:worker:"
QUEUES = ("control", "pipeline", "index", "research")


def _client(timeout: float = 1.0) -> redis.Redis:
    return redis.Redis.from_url(
        get_settings().redis_url, socket_connect_timeout=timeout, socket_timeout=timeout
    )


def _payload(**extra: Any) -> str:
    return json.dumps({"ts": time.time(), "pid": os.getpid(), **extra})


def write_beat_heartbeat(ttl_s: int | None = None) -> bool:
    ttl = ttl_s or get_settings().beat_heartbeat_ttl_s
    try:
        client = _client()
        try:
            client.set(BEAT_KEY, _payload(), ex=ttl)
        finally:
            client.close()
        return True
    except Exception:
        return False


def write_worker_heartbeat(hostname: str, queues: Iterable[str], ttl_s: int | None = None) -> bool:
    ttl = ttl_s or get_settings().worker_heartbeat_ttl_s
    try:
        client = _client()
        try:
            client.set(
                f"{WORKER_PREFIX}{hostname}", _payload(queues=sorted(queues), host=hostname), ex=ttl
            )
        finally:
            client.close()
        return True
    except Exception:
        return False


def start_worker_heartbeat(
    hostname: str | None = None,
    queues: Iterable[str] = (),
    interval_s: float | None = None,
) -> threading.Event:
    """Start the daemon heartbeat thread; ``set()`` the returned event to stop it."""
    host = hostname or socket.gethostname()
    qs = list(queues)
    every = interval_s or get_settings().worker_heartbeat_interval_s
    stop = threading.Event()

    def _loop() -> None:
        while not stop.is_set():
            write_worker_heartbeat(host, qs)
            stop.wait(every)

    threading.Thread(target=_loop, name="qurylys-heartbeat", daemon=True).start()
    return stop


def read_liveness(client: redis.Redis | None = None) -> dict[str, Any]:
    """``{"workers": [{"host", "queues", "age_s"}], "beat_age_s": float | None}``.

    Raises on Redis errors (the caller reports the dependency as unavailable instead).
    """
    own = client is None
    c = client or _client()
    try:
        now = time.time()
        workers: list[dict[str, Any]] = []
        for key in c.scan_iter(match=f"{WORKER_PREFIX}*", count=100):
            raw = c.get(key)
            if raw is None:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            workers.append(
                {
                    "host": data.get("host", ""),
                    "queues": list(data.get("queues", [])),
                    "age_s": round(now - float(data.get("ts", now)), 1),
                }
            )
        beat_raw = c.get(BEAT_KEY)
        beat_age: float | None = None
        if beat_raw is not None:
            try:
                beat_age = round(now - float(json.loads(beat_raw)["ts"]), 1)
            except (ValueError, KeyError, TypeError):
                beat_age = None
        return {"workers": workers, "beat_age_s": beat_age}
    finally:
        if own:
            c.close()


def evaluate(liveness: dict[str, Any], required_queues: Iterable[str] = QUEUES) -> dict[str, str]:
    """Reduce :func:`read_liveness` to readiness check values (``ok`` or a problem text)."""
    workers = liveness["workers"]
    covered: set[str] = set()
    for w in workers:
        covered.update(w["queues"])
    if not workers:
        w_state = "missing"
    else:
        missing = sorted(set(required_queues) - covered)
        w_state = "ok" if not missing else "missing_queues:" + ",".join(missing)
    return {"workers": w_state, "beat": "ok" if liveness["beat_age_s"] is not None else "missing"}
