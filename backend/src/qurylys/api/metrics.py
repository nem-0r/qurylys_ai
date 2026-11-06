"""Prometheus ``/metrics`` plus the request-id / access-log / HTTP-metrics middleware.

Internal endpoint: Caddy does not route it (only ``/api/*`` and ``/health*``); scrape it on the
compose network (``api:8000/metrics``). Disable with ``QURYLYS_METRICS_ENABLED=0``.

Where each family comes from (docs/OPERATIONS.md section 3):

* in-process (API): ``qurylys_http_requests_total``, ``qurylys_http_request_duration_seconds``
* computed at scrape from PostgreSQL (cached ``metrics_cache_ttl_s``; grouped counts only):
  ``qurylys_jobs{status}``, ``qurylys_oldest_queued_job_age_seconds``,
  ``qurylys_documents_by_index_status{status}``,
  ``qurylys_llm_calls_total{purpose,outcome,hosted}``,
  ``qurylys_llm_tokens_total{purpose,direction}``, ``qurylys_llm_cost_usd_total``,
  ``qurylys_llm_budget_refusals_total`` (ledger rows are append-only so these are true counters)
* from Redis: ``qurylys_queue_depth{queue}`` (LLEN), worker/beat heartbeat ages, and the worker-side
  counters/histograms written through :mod:`qurylys.core.telemetry` (``qurylys_job_runs_total``,
  ``qurylys_job_stage_seconds``, ``qurylys_sweeper_*``, ``qurylys_celery_task_seconds``)
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import redis
import structlog
from fastapi import APIRouter, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from prometheus_client.core import (
    CounterMetricFamily,
    GaugeMetricFamily,
    HistogramMetricFamily,
)
from sqlalchemy import func, select, text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from qurylys.core import heartbeat, telemetry
from qurylys.core.config import get_settings
from qurylys.core.logging import bind_context, clear_context
from qurylys.db.models import Document, ProcessingJob
from qurylys.db.research_models import LlmCallLedger
from qurylys.db.session import SessionLocal
from qurylys.storage.capacity import capacity

log = structlog.get_logger("qurylys.http")

REGISTRY = CollectorRegistry(auto_describe=False)
HTTP_REQUESTS = Counter(
    "qurylys_http_requests_total",
    "HTTP requests by method, route template and status code",
    ["method", "route", "status"],
    registry=REGISTRY,
)
HTTP_LATENCY = Histogram(
    "qurylys_http_request_duration_seconds",
    "HTTP request latency by method and route template",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120),
    registry=REGISTRY,
)

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_QUIET_PATHS = ("/health", "/metrics")
_KNOWN_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
SCRAPE_STATEMENT_TIMEOUT_MS = 3000  # a scrape must never hold a DB connection for long


class ObservabilityMiddleware:
    """Outermost ASGI middleware: request id, log context, access log line, HTTP metrics.

    The request id (supplied ``X-Request-ID`` if well formed, else a UUID) is injected back into the
    scope headers so the inner request-id middleware (api/errors.py) reuses it, echoes it in the
    response header and in problem+json bodies.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = [(k, v) for k, v in scope["headers"] if k != b"x-request-id"]
        supplied = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        rid = supplied if _REQUEST_ID_RE.match(supplied) else str(uuid.uuid4())
        headers.append((b"x-request-id", rid.encode()))
        scope["headers"] = headers
        bind_context(request_id=rid)
        status = 500
        started = time.perf_counter()

        async def _send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            elapsed = time.perf_counter() - started
            route = getattr(scope.get("route"), "path", None) or "unmatched"
            raw_method = str(scope["method"]).upper()
            method = raw_method if raw_method in _KNOWN_METHODS else "OTHER"  # bounded cardinality
            HTTP_REQUESTS.labels(method, route, str(status)).inc()
            HTTP_LATENCY.labels(method, route).observe(elapsed)
            path = scope["path"]
            if not path.startswith(_QUIET_PATHS) or status >= 500:
                log.info(
                    "http.request",
                    method=method,
                    route=route,
                    status=status,
                    duration_ms=round(elapsed * 1000, 1),
                )
            clear_context()


# ---- scrape-time collector ---------------------------------------------------------------------

_cache: dict[str, Any] = {"at": 0.0, "families": [], "by_source": {}}
_refresh_lock = threading.Lock()


def _db_families() -> list[Any]:
    out: list[Any] = []
    with SessionLocal() as s:
        # Deadline for every aggregate below (the ledger is unbounded): on timeout the source
        # fails and the collector keeps serving the last good families.
        s.execute(text(f"SET LOCAL statement_timeout = {int(SCRAPE_STATEMENT_TIMEOUT_MS)}"))
        jobs = GaugeMetricFamily(
            "qurylys_jobs", "Processing jobs by current status", labels=["status"]
        )
        for status, n in s.execute(
            select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)
        ):
            jobs.add_metric([status], n)
        out.append(jobs)

        oldest = s.scalar(
            select(func.min(ProcessingJob.queued_at)).where(ProcessingJob.status == "QUEUED")
        )
        age = GaugeMetricFamily(
            "qurylys_oldest_queued_job_age_seconds",
            "Age of the oldest QUEUED job (0 when none): the key backlog alert",
        )
        age.add_metric([], 0.0 if oldest is None else (datetime.now(UTC) - oldest).total_seconds())
        out.append(age)

        idx = GaugeMetricFamily(
            "qurylys_documents_by_index_status",
            "Documents by vector index status",
            labels=["status"],
        )
        by_status = {
            status: n
            for status, n in s.execute(
                select(Document.index_status, func.count()).group_by(Document.index_status)
            )
        }
        for status, n in by_status.items():
            idx.add_metric([status], n)
        out.append(idx)
        # Always present (0 when none) so an alert on "> 0" never depends on label existence.
        failed_index = GaugeMetricFamily(
            "qurylys_documents_index_failed",
            "Documents whose vector indexing ended in index_status=failed (needs operator)",
        )
        failed_index.add_metric([], by_status.get("failed", 0))
        out.append(failed_index)

        calls = CounterMetricFamily(
            "qurylys_llm_calls", "LLM provider attempts", labels=["purpose", "outcome", "hosted"]
        )
        tokens = CounterMetricFamily(
            "qurylys_llm_tokens", "LLM tokens", labels=["purpose", "direction"]
        )
        cost = CounterMetricFamily(
            "qurylys_llm_cost_usd",
            "LLM cost in USD (hosted only is non-zero)",
            labels=["purpose", "hosted"],
        )
        refusals = 0
        tok: dict[tuple[str, str], int] = defaultdict(int)
        usd: dict[tuple[str, str], float] = defaultdict(float)
        for purpose, outcome, hosted, n, tin, tout, usd_sum in s.execute(
            select(
                LlmCallLedger.purpose,
                LlmCallLedger.outcome,
                LlmCallLedger.is_hosted,
                func.count(),
                func.coalesce(func.sum(LlmCallLedger.input_tokens), 0),
                func.coalesce(func.sum(LlmCallLedger.output_tokens), 0),
                func.coalesce(func.sum(LlmCallLedger.cost_usd), 0),
            ).group_by(LlmCallLedger.purpose, LlmCallLedger.outcome, LlmCallLedger.is_hosted)
        ):
            h = "true" if hosted else "false"
            calls.add_metric([purpose, outcome, h], n)
            tok[(purpose, "input")] += int(tin or 0)
            tok[(purpose, "output")] += int(tout or 0)
            usd[(purpose, h)] += float(usd_sum or 0)
            if outcome == "budget_refused":
                refusals += n
        for (purpose, direction), v in tok.items():
            tokens.add_metric([purpose, direction], v)
        for (purpose, h), amount in usd.items():
            cost.add_metric([purpose, h], amount)
        ref = CounterMetricFamily(
            "qurylys_llm_budget_refusals", "LLM calls refused by the budget guard"
        )
        ref.add_metric([], refusals)
        out += [calls, tokens, cost, ref]
    return out


def _redis_families() -> list[Any]:
    from qurylys.jobs.celery_app import ALL_QUEUES  # lazy: keep API import light

    out: list[Any] = []
    client = redis.Redis.from_url(
        get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1
    )
    try:
        depth = GaugeMetricFamily(
            "qurylys_queue_depth", "Messages waiting per Celery queue", labels=["queue"]
        )
        for q in (*ALL_QUEUES, "celery"):  # `celery` = legacy default queue, should stay 0
            depth.add_metric([q], int(client.llen(q)))  # type: ignore[arg-type,unused-ignore]
        out.append(depth)

        live = heartbeat.read_liveness(client)
        wage = GaugeMetricFamily(
            "qurylys_worker_heartbeat_age_seconds",
            "Seconds since a live worker heartbeat",
            labels=["host"],
        )
        for w in live["workers"]:
            wage.add_metric([w["host"]], w["age_s"])
        up = GaugeMetricFamily("qurylys_workers_alive", "Workers with an unexpired heartbeat")
        up.add_metric([], len(live["workers"]))
        beat = GaugeMetricFamily(
            "qurylys_beat_heartbeat_age_seconds",
            "Seconds since the beat heartbeat task ran (NaN: never)",
        )
        beat.add_metric([], live["beat_age_s"] if live["beat_age_s"] is not None else float("nan"))
        out += [wage, up, beat]
        out += _telemetry_families(telemetry.read_all(client))
    finally:
        client.close()
    return out


def _telemetry_families(fields: dict[str, float]) -> list[Any]:
    counters: dict[str, Any] = {}
    gauges: dict[str, Any] = {}
    hist: dict[str, dict[tuple[tuple[str, str], ...], dict[str, Any]]] = defaultdict(
        lambda: defaultdict(lambda: {"buckets": [], "sum": 0.0})
    )
    for field, value in fields.items():
        name, labels = telemetry.decode(field)
        if name.endswith("_bucket"):
            le = labels.pop("le")
            key = tuple(sorted(labels.items()))
            hist[name[: -len("_bucket")]][key]["buckets"].append((le, value))
        elif name.endswith("_sum"):
            hist[name[: -len("_sum")]][tuple(sorted(labels.items()))]["sum"] = value
        elif name.endswith("_count"):
            continue  # implied by the +Inf bucket
        elif "timestamp" in name:
            fam = gauges.setdefault(name, GaugeMetricFamily(name, name, labels=sorted(labels)))
            fam.add_metric([labels[k] for k in sorted(labels)], value)
        else:
            base = name[: -len("_total")] if name.endswith("_total") else name
            fam = counters.setdefault(base, CounterMetricFamily(base, base, labels=sorted(labels)))
            fam.add_metric([labels[k] for k in sorted(labels)], value)
    out: list[Any] = [*counters.values(), *gauges.values()]
    for name, series in hist.items():
        label_names = sorted({k for key in series for k, _ in key})
        fam = HistogramMetricFamily(name, name, labels=label_names)
        for key, data in series.items():
            d = dict(key)
            buckets = sorted(
                data["buckets"], key=lambda b: float("inf") if b[0] == "+Inf" else float(b[0])
            )
            fam.add_metric([d.get(k, "") for k in label_names], buckets, data["sum"])
        out.append(fam)
    return out


def _storage_families() -> list[Any]:
    settings = get_settings()
    state = capacity(settings.storage_root)
    values = {
        "free_bytes": state.free_bytes,
        "used_bytes": state.used_bytes,
        "min_free_bytes": state.min_free_bytes,
        "max_bytes": state.max_storage_bytes,
        "admission_available": int(state.allows(settings.max_upload_bytes)),
    }
    return [
        GaugeMetricFamily("qurylys_storage_" + key, "Local storage " + key, value=value)
        for key, value in values.items()
    ]


class _ScrapeCollector:
    def collect(self) -> Iterable[Any]:
        ttl = get_settings().metrics_cache_ttl_s
        if not self._fresh(ttl):
            # Serialized refresh: concurrent cache misses wait for the one in flight and then
            # reuse its result instead of repeating the aggregate queries.
            with _refresh_lock:
                if not self._fresh(ttl):
                    self._refresh()
        yield from _cache["families"]

    @staticmethod
    def _fresh(ttl: float) -> bool:
        return bool(time.monotonic() - _cache["at"] < ttl and _cache["families"])

    @staticmethod
    def _refresh() -> None:
        by_source: dict[str, list[Any]] = dict(_cache.get("by_source") or {})
        errors = GaugeMetricFamily(
            "qurylys_metrics_source_errors", "1 when a scrape-time source failed", labels=["source"]
        )
        for source, fn in (
            ("database", _db_families),
            ("redis", _redis_families),
            ("storage", _storage_families),
        ):
            try:
                by_source[source] = fn()
                errors.add_metric([source], 0)
            except Exception as exc:
                # keep the last good families of this source (stale beats a hole in the series)
                log.warning("metrics.source_failed", source=source, error=type(exc).__name__)
                errors.add_metric([source], 1)
        families = [f for fams in by_source.values() for f in fams] + [errors]
        _cache.update(at=time.monotonic(), families=families, by_source=by_source)


REGISTRY.register(_ScrapeCollector())

router = APIRouter(tags=["system"])


@router.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Prometheus exposition (internal network only; not routed by Caddy)."""
    if not get_settings().metrics_enabled:
        return Response(status_code=404)
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
