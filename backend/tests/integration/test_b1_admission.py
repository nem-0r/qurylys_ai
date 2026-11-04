"""Finding #15: backpressure limits hold on every path and quotas are atomic."""

from __future__ import annotations

import contextlib
import io
import threading
import uuid
from typing import Any

import pytest
from conftest import RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload

from qurylys.api.errors import ApiProblem
from qurylys.core.config import Settings
from qurylys.db.models import Document, ProcessingJob
from qurylys.documents import service
from qurylys.documents.service import upload_document
from qurylys.jobs import state
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def test_process_and_reprocess_respect_the_active_job_cap(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = upload(client, project_id, make_pdf("a")).json()
    b = upload(client, project_id, make_pdf("b")).json()
    with session_factory() as s:  # B's first job is done, A's is still QUEUED
        s.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == uuid.UUID(b["job_id"]))
            .values(status=state.COMPLETED)
        )
        s.commit()
    monkeypatch.setattr(service, "get_settings", lambda: Settings(max_active_jobs=1))
    for path in ("process", "reprocess"):
        r = client.post(f"/api/v1/documents/{b['document_id']}/{path}")
        assert r.status_code == 429, (path, r.text)
        assert r.json()["type"].endswith("/quota-exceeded")
    with session_factory() as s:
        n = s.scalar(select(func.count()).select_from(ProcessingJob))
    assert n == 2  # nothing was created by the refused requests
    monkeypatch.setattr(service, "get_settings", lambda: Settings(max_active_jobs=2))
    assert client.post(f"/api/v1/documents/{b['document_id']}/process").status_code == 202
    assert a["document_id"]


def test_concurrent_uploads_cannot_overshoot_a_project_quota(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    enqueuer: RecordingEnqueuer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both requests pass the early quota check (0 documents). Without an atomic reservation
    both insert; with it the second one sees the first one's document and gets 429."""
    monkeypatch.setattr(service, "get_settings", lambda: Settings(max_documents_per_project=1))
    barrier = threading.Barrier(2, timeout=10)
    real_inspect = service._inspect_pdf

    def gated(path: str) -> int:
        with contextlib.suppress(threading.BrokenBarrierError):  # loser was serialised behind
            barrier.wait()
        return real_inspect(path)

    monkeypatch.setattr(service, "_inspect_pdf", gated)
    results: list[Any] = []

    def go(data: bytes) -> None:
        with session_factory() as s:
            try:
                results.append(
                    upload_document(
                        s, storage, enqueuer, project_id=uuid.UUID(project_id),
                        file=io.BytesIO(data), filename="a.pdf", doc_type=None,
                        idempotency_key=None, max_bytes=10_000_000,
                    )
                )  # fmt: skip
            except ApiProblem as exc:
                results.append(exc)

    threads = [threading.Thread(target=go, args=(make_pdf(f"q{i}"),)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    with session_factory() as s:
        docs = s.scalar(select(func.count()).select_from(Document))
    assert docs == 1
    assert sorted(type(r).__name__ for r in results) == ["ApiProblem", "dict"]
    assert [r.status for r in results if isinstance(r, ApiProblem)] == [429]
