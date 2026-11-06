"""B4: /metrics against a real database and Redis."""

import uuid

from fastapi.testclient import TestClient

from qurylys.api import metrics as metrics_mod


def test_metrics_exposes_db_redis_and_http_families(client: TestClient) -> None:
    metrics_mod._cache.update(at=0.0, families=[])  # bypass the scrape cache
    client.get("/health")
    r = client.get("/metrics")
    assert r.status_code == 200
    body = r.text
    for family in (
        "qurylys_http_requests_total",
        "qurylys_http_request_duration_seconds_bucket",
        "qurylys_oldest_queued_job_age_seconds",
        "qurylys_llm_budget_refusals_total",
        'qurylys_queue_depth{queue="control"}',
        "qurylys_workers_alive",
        'qurylys_metrics_source_errors{source="database"} 0.0',
        'qurylys_metrics_source_errors{source="redis"} 0.0',
    ):
        assert family in body, family


def test_metrics_counts_jobs_and_index_status(client: TestClient) -> None:
    metrics_mod._cache.update(at=0.0, families=[])
    p = client.post("/api/v1/projects", json={"name": "m"}).json()
    assert p["id"]
    metrics_mod._cache.update(at=0.0, families=[])
    body = client.get("/metrics").text
    assert "qurylys_documents_by_index_status" in body or "qurylys_jobs" in body


def test_request_id_header_is_echoed(client: TestClient) -> None:
    r = client.get("/health", headers={"X-Request-ID": "trace-77"})
    assert r.headers["X-Request-ID"] == "trace-77"


def _gauge(body: str) -> float:
    lines = [ln for ln in body.splitlines() if ln.startswith("qurylys_documents_index_failed ")]
    assert len(lines) == 1, "gauge must always be present"
    return float(lines[0].split()[1])


def test_failed_index_documents_are_surfaced_as_a_dedicated_gauge(
    client: TestClient, project_id: str, session_factory, monkeypatch
) -> None:
    from sqlalchemy import update

    monkeypatch.setattr(metrics_mod, "SessionLocal", session_factory)  # metrics read the test DB
    monkeypatch.setitem(metrics_mod._cache, "by_source", {})

    from qurylys.db.models import Document

    metrics_mod._cache.update(at=0.0, families=[])
    before = _gauge(client.get("/metrics").text)
    from conftest import make_pdf
    from test_api_projects_documents import upload

    doc_id = upload(client, project_id, make_pdf("INDEX FAIL")).json()["document_id"]
    with session_factory.begin() as s:
        s.execute(
            update(Document).where(Document.id == uuid.UUID(doc_id)).values(index_status="failed")
        )
    metrics_mod._cache.update(at=0.0, families=[])
    assert _gauge(client.get("/metrics").text) == before + 1
