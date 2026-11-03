"""process / reprocess / cancel endpoints, zombie fencing, upload size guard."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner, sample_output
from test_api_projects_documents import blobs, upload

from qurylys.core.config import Settings
from qurylys.db.ids import new_id
from qurylys.db.models import (
    Document,
    ExtractedField,
    ExtractionRun,
    JobAttempt,
    ProcessingJob,
)
from qurylys.jobs import state
from qurylys.jobs.runner import PipelineOutput
from qurylys.jobs.service import (
    Outcome,
    _persist_results,
    attempt_is_current,
    claim_job,
    run_job,
    sweep_stuck_jobs,
)
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.fixture
def doc(client: TestClient, project_id: str) -> tuple[str, str]:
    body = upload(client, project_id, make_pdf("control")).json()
    return body["document_id"], body["job_id"]


def finish(sf: sessionmaker[Session], storage: LocalStorage, job_id: str) -> Outcome:
    return run_job(uuid.UUID(job_id), session_factory=sf, storage=storage, runner=StubRunner())


def assert_problem(r, status: int, slug: str) -> dict:  # type: ignore[no-untyped-def]
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["type"].endswith("/" + slug)
    return body


# ---- process / reprocess ------------------------------------------------------------------


def test_process_conflicts_while_upload_job_is_active(
    client: TestClient, doc: tuple[str, str], enqueuer: RecordingEnqueuer
) -> None:
    doc_id, job_id = doc
    r = client.post(f"/api/v1/documents/{doc_id}/process")
    body = assert_problem(r, 409, "job-active")
    assert body["active_job_id"] == job_id
    assert len(enqueuer.calls) == 1  # only the upload job was published


def test_process_after_failure_creates_a_new_job(
    client: TestClient,
    doc: tuple[str, str],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    enqueuer: RecordingEnqueuer,
) -> None:
    doc_id, job_id = doc
    cancelled = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert cancelled.status_code == 200
    r = client.post(f"/api/v1/documents/{doc_id}/process")
    assert r.status_code == 202
    new = r.json()
    assert new["status"] == "QUEUED" and new["kind"] == "process" and new["id"] != job_id
    assert r.headers["location"] == f"/api/v1/jobs/{new['id']}"
    assert enqueuer.calls[-1] == uuid.UUID(new["id"])
    assert finish(session_factory, storage, new["id"]) is Outcome.COMPLETED


def test_process_unknown_document_is_404(client: TestClient) -> None:
    r = client.post(f"/api/v1/documents/{uuid.uuid4()}/process")
    assert_problem(r, 404, "not-found")


def test_reprocess_creates_new_run_and_preserves_old(
    client: TestClient,
    doc: tuple[str, str],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, job_id = doc
    assert finish(session_factory, storage, job_id) is Outcome.COMPLETED
    first = client.get(f"/api/v1/documents/{doc_id}/fields").json()["extraction_run_id"]

    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule"]})
    assert r.status_code == 202 and r.json()["kind"] == "reprocess"
    assert finish(session_factory, storage, r.json()["id"]) is Outcome.COMPLETED

    second = client.get(f"/api/v1/documents/{doc_id}/fields").json()["extraction_run_id"]
    assert second != first
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(ExtractionRun)) == 2
        assert s.scalar(select(func.count()).select_from(ExtractedField)) == 4
    old = client.get(f"/api/v1/documents/{doc_id}/fields?run_id={first}").json()
    assert [f["field_name"] for f in old["fields"]] == ["contract_number", "total_amount"]
    assert len(client.get(f"/api/v1/documents/{doc_id}/jobs").json()) == 2


def test_reprocess_rejects_unsupported_method_and_active_job(
    client: TestClient, doc: tuple[str, str]
) -> None:
    doc_id, _ = doc
    bad = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["llm"]})
    assert_problem(bad, 422, "validation-error")
    assert_problem(client.post(f"/api/v1/documents/{doc_id}/reprocess"), 409, "job-active")


def test_process_idempotency_key(
    client: TestClient, doc: tuple[str, str], enqueuer: RecordingEnqueuer
) -> None:
    doc_id, job_id = doc
    client.post(f"/api/v1/jobs/{job_id}/cancel")
    h = {"Idempotency-Key": "k-1"}
    a = client.post(f"/api/v1/documents/{doc_id}/process", headers=h)
    b = client.post(f"/api/v1/documents/{doc_id}/process", headers=h)
    assert a.status_code == b.status_code == 202
    assert a.json()["id"] == b.json()["id"]
    assert len(enqueuer.calls) == 2  # upload + one process; the replay did not publish
    other = client.post(f"/api/v1/documents/{doc_id}/reprocess", headers=h)  # other scope: 409
    assert_problem(other, 409, "job-active")


def test_db_allows_only_one_active_job_per_document(
    doc: tuple[str, str], session_factory: sessionmaker[Session]
) -> None:
    doc_id, _ = doc
    with session_factory() as s:
        s.add(ProcessingJob(id=new_id(), document_id=uuid.UUID(doc_id), status="QUEUED"))
        with pytest.raises(IntegrityError):
            s.commit()


# ---- cancel -------------------------------------------------------------------------------


def test_cancel_queued_job_is_immediate_and_not_claimable(
    client: TestClient,
    doc: tuple[str, str],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = doc
    r = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert r.status_code == 200
    assert r.json()["status"] == "CANCELLED" and r.json()["cancel_requested"] is True
    assert r.json()["finished_at"]
    assert finish(session_factory, storage, job_id) is Outcome.SKIPPED
    assert_problem(client.post(f"/api/v1/jobs/{job_id}/cancel"), 409, "job-terminal")


def test_cancel_processing_job_sets_flag_and_results_are_kept(
    client: TestClient,
    doc: tuple[str, str],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, job_id = doc
    with session_factory() as s:
        assert claim_job(s, uuid.UUID(job_id)) is not None
    r = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert r.status_code == 200
    assert r.json()["status"] == "PROCESSING" and r.json()["cancel_requested"] is True
    # the worker finishes at the stage boundary: job ends CANCELLED, results are kept
    with session_factory() as s:
        attempt = s.scalars(select(JobAttempt)).one()
        job = s.get_one(ProcessingJob, uuid.UUID(job_id))
        _persist_results(s, job, attempt, sample_output())
        s.commit()
    assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "CANCELLED"
    assert client.get(f"/api/v1/documents/{doc_id}/fields").json()["fields"]


def test_cancel_unknown_job_is_404_and_terminal_is_409(
    client: TestClient,
    doc: tuple[str, str],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    assert_problem(client.post(f"/api/v1/jobs/{uuid.uuid4()}/cancel"), 404, "not-found")
    _, job_id = doc
    finish(session_factory, storage, job_id)
    assert_problem(client.post(f"/api/v1/jobs/{job_id}/cancel"), 409, "job-terminal")


# ---- zombie fencing -----------------------------------------------------------------------


def test_zombie_worker_cannot_overwrite_a_newer_attempt(
    doc: tuple[str, str],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id_s = doc
    job_id = uuid.UUID(job_id_s)

    class Zombie(StubRunner):
        def run(self, pdf_path: Path) -> PipelineOutput:
            # While this worker is "stuck", its lease expires, the sweeper reclaims the job
            # and a second worker claims it (attempt 2).
            sweep_stuck_jobs(
                session_factory,
                lambda _id: None,
                now=datetime.now(UTC) + timedelta(hours=2),
            )
            with session_factory() as s:
                assert s.scalar(select(ProcessingJob.status)) == "QUEUED"
                second = claim_job(s, job_id)
                assert second is not None and second.attempt_no == 2
            return super().run(pdf_path)

    outcome = run_job(job_id, session_factory=session_factory, storage=storage, runner=Zombie())
    assert outcome is Outcome.DISCARDED

    with session_factory() as s:
        job = s.get_one(ProcessingJob, job_id)
        assert job.status == "PROCESSING" and job.current_run_id is None
        statuses = {a.attempt_no: a.status for a in s.scalars(select(JobAttempt))}
        assert statuses == {1: "failed", 2: "running"}
        assert s.scalar(select(func.count()).select_from(ExtractionRun)) == 0
        assert s.scalar(select(func.count()).select_from(ExtractedField)) == 0
        assert s.get_one(Document, job.document_id).status == "UPLOADED"


def test_zombie_failure_does_not_fail_a_newer_attempt(
    doc: tuple[str, str],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    job_id = uuid.UUID(doc[1])

    class ZombieBoom(StubRunner):
        def run(self, pdf_path: Path) -> PipelineOutput:
            sweep_stuck_jobs(
                session_factory, lambda _id: None, now=datetime.now(UTC) + timedelta(hours=2)
            )
            with session_factory() as s:
                claim_job(s, job_id)
            raise RuntimeError("late crash")

    outcome = run_job(job_id, session_factory=session_factory, storage=storage, runner=ZombieBoom())
    assert outcome is Outcome.DISCARDED
    with session_factory() as s:
        assert s.scalar(select(ProcessingJob.status)) == "PROCESSING"


def test_state_guard_blocks_transition_for_foreign_attempt(
    doc: tuple[str, str], session_factory: sessionmaker[Session]
) -> None:
    job_id = uuid.UUID(doc[1])
    with session_factory() as s:
        attempt = claim_job(s, job_id)
        assert attempt is not None
        with pytest.raises(state.IllegalTransition):
            state.transition(
                s, job_id, state.COMPLETED, guard=attempt_is_current(job_id, uuid.uuid4())
            )
        s.rollback()
        s.execute(update(JobAttempt).values(status="failed"))
        with pytest.raises(state.IllegalTransition):
            state.transition(
                s, job_id, state.COMPLETED, guard=attempt_is_current(job_id, attempt.id)
            )


# ---- upload size guard --------------------------------------------------------------------


def test_oversized_content_length_is_rejected_before_parsing(
    client: TestClient,
    project_id: str,
    storage: LocalStorage,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "qurylys.api.upload_limit.get_settings", lambda: Settings(max_upload_bytes=1000)
    )
    r = upload(client, project_id, b"%PDF-" + b"x" * 200_000)
    body = assert_problem(r, 413, "payload-too-large")
    assert body["code"] == "E_TOO_LARGE" and r.headers["x-request-id"]
    assert blobs(storage) == []
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 0


def test_chunked_oversized_body_without_content_length_is_rejected(
    client: TestClient, project_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "qurylys.api.upload_limit.get_settings", lambda: Settings(max_upload_bytes=1000)
    )

    def chunks():  # type: ignore[no-untyped-def]
        for _ in range(8):
            yield b"y" * 20_000

    r = client.post(
        f"/api/v1/projects/{project_id}/documents",
        content=chunks(),
        headers={"content-type": "multipart/form-data; boundary=zz"},
    )
    assert_problem(r, 413, "payload-too-large")


def test_small_upload_passes_the_guard_and_other_routes_are_untouched(
    client: TestClient, project_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "qurylys.api.upload_limit.get_settings", lambda: Settings(max_upload_bytes=50_000)
    )
    assert upload(client, project_id, make_pdf("ok")).status_code == 202
    big_json = client.post("/api/v1/projects", json={"name": "x", "description": "d" * 1900})
    assert big_json.status_code == 201
