"""B4: Celery queue routing, request-id propagation, heartbeat evaluation, readiness, metrics."""

from __future__ import annotations

import time
from typing import Any

import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient

from qurylys.api import main as main_mod
from qurylys.api.errors import install_error_handlers
from qurylys.api.metrics import ObservabilityMiddleware, _telemetry_families
from qurylys.core import heartbeat, telemetry
from qurylys.core.config import Settings
from qurylys.core.logging import install_celery_hooks
from qurylys.jobs.celery_app import ALL_QUEUES, HEAVY_QUEUES, celery_app

# --- queues -------------------------------------------------------------------------------------


celery_app.loader.import_default_modules()  # `include=` is lazy: register every task


def _queue_of(task_name: str) -> str:
    return str(celery_app.amqp.router.route({}, task_name)["queue"].name)


@pytest.mark.parametrize(
    ("task", "queue"),
    [
        ("qurylys.process_document", "pipeline"),
        ("qurylys.index_document", "index"),
        ("qurylys.research_run_batch", "research"),
        ("qurylys.sweep_stuck_jobs", "control"),
        ("qurylys.sweep_unindexed_documents", "control"),
        ("qurylys.purge_idempotency_records", "control"),
        ("qurylys.research_reconcile", "control"),
        ("qurylys.heartbeat", "control"),
    ],
)
def test_task_routes(task: str, queue: str) -> None:
    assert task in celery_app.tasks
    assert _queue_of(task) == queue


def test_every_application_task_is_explicitly_routed() -> None:
    names = {n for n in celery_app.tasks if n.startswith("qurylys.")}
    routes = celery_app.conf.task_routes
    assert names and names <= set(routes), names - set(routes)
    assert {r["queue"] for r in routes.values()} <= set(ALL_QUEUES)


def test_all_beat_entries_target_control_and_heavy_queues_exclude_it() -> None:
    for name, entry in celery_app.conf.beat_schedule.items():
        assert entry["options"]["queue"] == "control", name
        assert _queue_of(entry["task"]) == "control", name
    assert "control" not in HEAVY_QUEUES
    assert {q.name for q in celery_app.conf.task_queues} == set(ALL_QUEUES)
    assert "qurylys.heartbeat" in {e["task"] for e in celery_app.conf.beat_schedule.values()}


def test_request_id_is_copied_into_task_headers() -> None:
    from celery.signals import before_task_publish

    install_celery_hooks()
    headers: dict[str, Any] = {}
    structlog.contextvars.bind_contextvars(request_id="req-123")
    try:
        before_task_publish.send(sender="qurylys.process_document", headers=headers)
    finally:
        structlog.contextvars.clear_contextvars()
    assert headers["request_id"] == "req-123"


# --- heartbeat ----------------------------------------------------------------------------------


def test_evaluate_liveness() -> None:
    none = {"workers": [], "beat_age_s": None}
    assert heartbeat.evaluate(none) == {"workers": "missing", "beat": "missing"}
    partial = {"workers": [{"host": "a", "queues": ["control"], "age_s": 1}], "beat_age_s": 5.0}
    assert heartbeat.evaluate(partial) == {
        "workers": "missing_queues:index,pipeline,research",
        "beat": "ok",
    }
    full = {
        "workers": [
            {"host": "a", "queues": ["control"], "age_s": 1},
            {"host": "b", "queues": ["pipeline", "index", "research"], "age_s": 2},
        ],
        "beat_age_s": 1.0,
    }
    assert heartbeat.evaluate(full) == {"workers": "ok", "beat": "ok"}


class _FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value

    def get(self, key: str) -> str | None:
        return self.data.get(key)

    def scan_iter(self, match: str, count: int = 0) -> list[str]:
        prefix = match.rstrip("*")
        return [k for k in self.data if k.startswith(prefix)]

    def close(self) -> None:  # pragma: no cover
        pass


def test_write_and_read_heartbeat_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis()
    monkeypatch.setattr(heartbeat, "_client", lambda timeout=1.0: fake)
    assert heartbeat.write_beat_heartbeat()
    assert heartbeat.write_worker_heartbeat("w1", ["control", "index"])
    live = heartbeat.read_liveness(fake)  # type: ignore[arg-type]
    assert live["beat_age_s"] is not None and live["beat_age_s"] < 5
    assert live["workers"][0]["host"] == "w1" and live["workers"][0]["queues"] == [
        "control",
        "index",
    ]


def test_worker_heartbeat_thread_writes_and_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis()
    monkeypatch.setattr(heartbeat, "_client", lambda timeout=1.0: fake)
    stop = heartbeat.start_worker_heartbeat("w9", ["control"], interval_s=0.05)
    deadline = time.time() + 2
    while not fake.data and time.time() < deadline:
        time.sleep(0.02)
    stop.set()
    assert f"{heartbeat.WORKER_PREFIX}w9" in fake.data


def test_heartbeat_write_never_raises_when_redis_down(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(timeout: float = 1.0) -> Any:
        raise ConnectionError("down")

    monkeypatch.setattr(heartbeat, "_client", boom)
    assert heartbeat.write_beat_heartbeat() is False


# --- readiness ----------------------------------------------------------------------------------


class _Conn:
    def __enter__(self) -> _Conn:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def execute(self, *_: object) -> None:
        return None


class _Eng:
    def connect(self) -> _Conn:
        return _Conn()


def _ready(monkeypatch: pytest.MonkeyPatch, *, require: bool, workers: str) -> Any:
    monkeypatch.setattr(main_mod, "engine", _Eng())
    monkeypatch.setattr(main_mod, "_redis_ok", lambda: True)
    monkeypatch.setattr(main_mod, "_worker_liveness", lambda: {"workers": workers, "beat": workers})
    monkeypatch.setattr(main_mod, "get_settings", lambda: Settings(health_require_workers=require))
    return TestClient(main_mod.app).get("/health/ready")


def test_readiness_degraded_but_200_without_workers_in_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    r = _ready(monkeypatch, require=False, workers="missing")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded" and r.json()["workers"] == "missing"


def test_readiness_503_without_workers_when_required(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _ready(monkeypatch, require=True, workers="missing").status_code == 503
    assert _ready(monkeypatch, require=True, workers="ok").status_code == 200


# --- request id middleware ----------------------------------------------------------------------


def _probe_app() -> FastAPI:
    app = FastAPI()

    @app.get("/probe")
    def probe() -> dict[str, Any]:
        return dict(structlog.contextvars.get_contextvars())

    install_error_handlers(app)
    app.add_middleware(ObservabilityMiddleware)
    return app


def test_request_id_is_bound_for_handlers_and_echoed() -> None:
    c = TestClient(_probe_app())
    r = c.get("/probe", headers={"X-Request-ID": "abc-1"})
    assert r.headers["X-Request-ID"] == "abc-1"
    assert r.json()["request_id"] == "abc-1"
    r2 = c.get("/probe", headers={"X-Request-ID": "bad id with spaces"})
    assert r2.headers["X-Request-ID"] != "bad id with spaces"
    assert r2.json()["request_id"] == r2.headers["X-Request-ID"]
    assert structlog.contextvars.get_contextvars() == {}  # cleared after the request


def test_http_metrics_use_route_template() -> None:
    from prometheus_client import generate_latest

    from qurylys.api.metrics import REGISTRY

    app = FastAPI()

    @app.get("/items/{item_id}")
    def item(item_id: str) -> dict[str, str]:
        return {"id": item_id}

    install_error_handlers(app)
    app.add_middleware(ObservabilityMiddleware)
    c = TestClient(app)
    c.get("/items/1")
    c.get("/items/2")
    c.get("/nope")
    text = generate_latest(REGISTRY).decode()
    assert 'route="/items/{item_id}",status="200"' in text
    assert 'route="unmatched",status="404"' in text
    assert "/items/1" not in text


# --- telemetry -> prometheus --------------------------------------------------------------------


def test_telemetry_fields_become_counter_histogram_and_gauge() -> None:
    enc = telemetry.encode
    fields = {
        enc("qurylys_job_runs_total", {"outcome": "completed"}): 3.0,
        enc("qurylys_sweeper_jobs_total", {"action": "reclaimed"}): 2.0,
        enc("qurylys_job_stage_seconds_bucket", {"stage": "ocr", "le": "1"}): 1.0,
        enc("qurylys_job_stage_seconds_bucket", {"stage": "ocr", "le": "+Inf"}): 2.0,
        enc("qurylys_job_stage_seconds_sum", {"stage": "ocr"}): 7.5,
        enc("qurylys_job_stage_seconds_count", {"stage": "ocr"}): 2.0,
        enc("qurylys_sweeper_last_run_timestamp", {"sweeper": "jobs"}): 1700000000.0,
    }
    fams = {f.name: f for f in _telemetry_families(fields)}
    assert fams["qurylys_job_runs"].samples[0].value == 3.0
    assert fams["qurylys_sweeper_jobs"].samples[0].labels == {"action": "reclaimed"}
    hist = fams["qurylys_job_stage_seconds"]
    assert {s.name for s in hist.samples} >= {
        "qurylys_job_stage_seconds_bucket",
        "qurylys_job_stage_seconds_sum",
        "qurylys_job_stage_seconds_count",
    }
    assert fams["qurylys_sweeper_last_run_timestamp"].samples[0].value == 1700000000.0


def test_request_id_reaches_the_worker_task_end_to_end() -> None:
    """In-memory broker + in-process worker: header written at publish, rebound in task_prerun."""
    from celery import Celery
    from celery.contrib.testing.worker import start_worker

    install_celery_hooks()
    app = Celery("b4-e2e", broker="memory://", backend="cache+memory://")

    @app.task(bind=True, name="b4.probe")
    def probe(self: Any) -> list[str | None]:
        return [
            self.request.get("request_id"),
            structlog.contextvars.get_contextvars().get("request_id"),
        ]

    with start_worker(app, perform_ping_check=False, loglevel="ERROR"):
        structlog.contextvars.bind_contextvars(request_id="rid-e2e")
        try:
            assert probe.delay().get(timeout=15) == ["rid-e2e", "rid-e2e"]
        finally:
            structlog.contextvars.clear_contextvars()
