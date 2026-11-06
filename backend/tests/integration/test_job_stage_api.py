"""Latest-attempt stage facts reach the API without leaking native/provider exception input."""

import uuid
from datetime import UTC, datetime

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner, sample_output
from test_api_projects_documents import upload

from qurylys.api.v1.jobs import jobs_out
from qurylys.db.ids import new_id
from qurylys.db.models import JobAttempt, JobStage, ProcessingJob
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def test_partial_job_returns_only_latest_attempt_stage_states(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    receipt = upload(client, project_id, make_pdf("stage facts")).json()
    job_id = uuid.UUID(receipt["job_id"])
    with session_factory() as db:
        job = db.get(ProcessingJob, job_id)
        assert job is not None
        job.status = "PARTIALLY_COMPLETED"
        job.finished_at = datetime.now(UTC)
        db.add_all(
            [
                JobAttempt(
                    id=new_id(),
                    job_id=job_id,
                    attempt_no=1,
                    status="failed",
                    stage_timings={"ocr": 99},
                ),
                JobAttempt(
                    id=new_id(),
                    job_id=job_id,
                    attempt_no=2,
                    status="partial",
                    stage_timings={"text": 12, "ocr": 0},
                ),
                JobStage(
                    id=new_id(),
                    job_id=job_id,
                    attempt_no=1,
                    stage="ocr",
                    status="succeeded",
                    duration_ms=99,
                ),
                JobStage(
                    id=new_id(),
                    job_id=job_id,
                    attempt_no=2,
                    stage="ocr",
                    status="failed",
                    duration_ms=0,
                    error_code="secret-native-sql",
                    error_detail="SELECT private document; api-key=secret",
                ),
                JobStage(
                    id=new_id(),
                    job_id=job_id,
                    attempt_no=2,
                    stage="text",
                    status="succeeded",
                    duration_ms=12,
                ),
                JobStage(
                    id=new_id(),
                    job_id=job_id,
                    attempt_no=2,
                    stage="llm",
                    status="skipped",
                    duration_ms=None,
                ),
            ]
        )
        db.commit()
    response = client.get(f"/api/v1/jobs/{job_id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "PARTIALLY_COMPLETED"
    assert body["latest_attempt_no"] == 2 and body["attempts"] == 2
    assert body["stage_timings"] == {"text": 12, "ocr": 0}
    assert body["stages"] == [
        {"stage": "text", "status": "succeeded", "duration_ms": 12, "error_code": None},
        {"stage": "ocr", "status": "failed", "duration_ms": 0, "error_code": "stage_failed"},
        {"stage": "llm", "status": "skipped", "duration_ms": None, "error_code": None},
    ]
    assert "secret" not in response.text and "private" not in response.text
    history = client.get(f"/api/v1/documents/{receipt['document_id']}/jobs")
    assert history.status_code == 200 and history.json()[0]["stages"] == body["stages"]

    # A fresh running retry must not claim that the previous attempt's stages succeeded/failed.
    with session_factory() as db:
        db.add(JobAttempt(id=new_id(), job_id=job_id, attempt_no=3, status="running"))
        db.commit()
    body = client.get(f"/api/v1/jobs/{job_id}").json()
    assert body["latest_attempt_no"] == 3 and body["stages"] == []
    assert body["stage_timings"] is None


def test_job_stage_serialization_query_count_does_not_grow_with_jobs(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session], engine: Engine
) -> None:
    ids = [
        uuid.UUID(upload(client, project_id, make_pdf(f"job-{i}")).json()["job_id"])
        for i in range(4)
    ]
    with session_factory() as db:
        for job_id in ids:
            db.add(JobAttempt(id=new_id(), job_id=job_id, attempt_no=1, status="partial"))
            db.add(JobStage(id=new_id(), job_id=job_id, attempt_no=1, stage="ocr", status="failed"))
        db.commit()
        jobs = [db.get(ProcessingJob, job_id) for job_id in ids]
        assert all(job is not None for job in jobs)
        statements: list[str] = []

        def record(*args: object) -> None:
            statements.append(str(args[2]))

        event.listen(engine, "before_cursor_execute", record)
        try:
            small = jobs_out(db, jobs[:1])
            one = len(statements)
            statements.clear()
            many = jobs_out(db, jobs)
        finally:
            event.remove(engine, "before_cursor_execute", record)
        assert len(small) == 1 and len(many) == 4
        assert len(statements) == one == 3
        assert all(row.stages[0].status == "failed" for row in many)


def test_pipeline_partial_failure_is_identifiable_in_public_stage_payload(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    receipt = upload(client, project_id, make_pdf("partial pipeline")).json()
    run_job(
        uuid.UUID(receipt["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(sample_output(stage_errors={"ocr": "provider rejected secret-input"})),
    )
    response = client.get(f"/api/v1/jobs/{receipt['job_id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "PARTIALLY_COMPLETED"
    by_stage = {row["stage"]: row for row in body["stages"]}
    assert by_stage["text"]["status"] == "succeeded"
    assert by_stage["ocr"] == {
        "stage": "ocr",
        "status": "failed",
        "duration_ms": 0,
        "error_code": "stage_failed",
    }
    assert "secret-input" not in response.text
