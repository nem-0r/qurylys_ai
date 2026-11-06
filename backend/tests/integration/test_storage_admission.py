"""Capacity refusal precedes both stream inspection and expensive pipeline work."""

import uuid
from pathlib import Path

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload

from qurylys.core.config import get_settings
from qurylys.jobs.runner import PipelineOutput
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def test_pipeline_capacity_failure_skips_runner(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = upload(client, project_id, make_pdf("capacity")).json()
    monkeypatch.setattr(get_settings(), "storage_max_bytes", 1)

    class NoRunner:
        def run(self, pdf_path: Path, methods=None) -> PipelineOutput:
            pytest.fail("capacity refusal must precede pipeline")

    outcome = run_job(
        uuid.UUID(body["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=NoRunner(),
    )
    assert outcome is Outcome.RETRYING
    assert client.get(f"/api/v1/jobs/{body['job_id']}").json()["status"] == "QUEUED"


def test_upload_refusal_preserves_existing_original(
    client: TestClient,
    project_id: str,
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    upload(client, project_id, make_pdf("existing"))
    originals = {p: p.read_bytes() for p in (storage._root / "originals").rglob("*.pdf")}
    monkeypatch.setattr(get_settings(), "storage_max_bytes", 1)
    response = upload(client, project_id, make_pdf("blocked"))
    assert response.status_code == 503
    assert {p: p.read_bytes() for p in originals} == originals
    assert not list((storage._root / "tmp").iterdir())
