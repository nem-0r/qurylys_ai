import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from stubs import FlakyRunner, StubRunner, sample_output
from test_api_projects_documents import upload

from qurylys.db.ids import new_id
from qurylys.db.models import (
    Document,
    ExtractedField,
    ExtractionRun,
    JobAttempt,
    JobStage,
    ProcessingJob,
)
from qurylys.jobs import state
from qurylys.jobs.runner import PipelineOutput, PipelineRunner
from qurylys.jobs.service import Outcome, run_job, sweep_stuck_jobs
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.fixture
def queued(client: TestClient, project_id: str) -> tuple[uuid.UUID, uuid.UUID]:
    body = upload(client, project_id, make_pdf("job")).json()
    return uuid.UUID(body["document_id"]), uuid.UUID(body["job_id"])


def go(
    sf: sessionmaker[Session],
    storage: LocalStorage,
    job_id: uuid.UUID,
    runner: PipelineRunner,
    max_attempts: int = 3,
) -> Outcome:
    return run_job(
        job_id, session_factory=sf, storage=storage, runner=runner, max_attempts=max_attempts
    )


def count(sf: sessionmaker[Session], model: type) -> int:
    with sf() as s:
        return s.scalar(select(func.count()).select_from(model)) or 0


def test_happy_path_persists_everything(
    client: TestClient,
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, job_id = queued
    assert go(session_factory, storage, job_id, StubRunner()) is Outcome.COMPLETED

    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["status"] == "COMPLETED"
    assert job["attempts"] == 1
    assert job["stage_timings"] == {"inspect": 12, "text": 140, "extract": 5}
    assert job["finished_at"]

    assert client.get(f"/api/v1/documents/{doc_id}").json()["status"] == "PROCESSED"
    assert client.get(f"/api/v1/documents/{doc_id}").json()["doc_type"] == "contract"
    pages = client.get(f"/api/v1/documents/{doc_id}/pages").json()
    assert pages == [
        {
            "page_no": 1,
            "width": 595.0,
            "height": 842.0,
            "rotation": 0,
            "has_text_layer": True,
            "is_probably_scanned": False,
        }
    ]
    data = client.get(f"/api/v1/documents/{doc_id}/fields").json()
    assert data["extraction_run_id"]
    by_name = {f["field_name"]: f for f in data["fields"]}
    amount = by_name["total_amount"]
    assert amount["normalized_value"] == "1250000.00"  # money has scale 2 in the API
    assert amount["current_value"] == "1250000.00"
    assert amount["evidence_status"] == "located"
    assert amount["evidence"] == [
        {
            "page_no": 1,
            "bbox": [72.0, 90.0, 200.0, 104.0],
            "page_width": 595.0,
            "page_height": 842.0,
            "text_span": "1 250 000,00",
            "source": "text_layer",
        }
    ]
    assert by_name["contract_number"]["evidence_status"] == "unlocated"
    with session_factory() as s:
        stages = {st.stage: st.status for st in s.scalars(select(JobStage))}
    assert stages == {"inspect": "succeeded", "text": "succeeded", "extract": "succeeded"}


def test_partial_and_failure_outcomes(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    class Boom:
        def run(self, pdf_path: Path) -> PipelineOutput:
            raise RuntimeError("bug")

    def fresh(text: str) -> tuple[uuid.UUID, uuid.UUID]:
        b = upload(client, project_id, make_pdf(text)).json()
        return uuid.UUID(b["document_id"]), uuid.UUID(b["job_id"])

    _, partial_job = fresh("partial")
    out = sample_output(stage_errors={"extract": "llm timeout"})
    assert go(session_factory, storage, partial_job, StubRunner(out)) is Outcome.PARTIAL
    assert client.get(f"/api/v1/jobs/{partial_job}").json()["status"] == "PARTIALLY_COMPLETED"
    with session_factory() as s:
        failed_stage = s.scalar(
            select(JobStage).where(JobStage.job_id == partial_job, JobStage.status == "failed")
        )
        assert failed_stage is not None
        assert failed_stage.stage == "extract"
        assert failed_stage.error_detail == "llm timeout"

    doc_id, bug_job = fresh("bug")
    assert go(session_factory, storage, bug_job, Boom()) is Outcome.FAILED
    job = client.get(f"/api/v1/jobs/{bug_job}").json()
    assert job["status"] == "FAILED"
    assert job["error"]["category"] == "internal"
    assert client.get(f"/api/v1/documents/{doc_id}").json()["status"] == "PROCESSING_FAILED"
    assert client.get(f"/api/v1/documents/{doc_id}/fields").json() == {
        "extraction_run_id": None,
        "fields": [],
    }


def test_unconfigured_runner_fails_permanently(
    client: TestClient,
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    from qurylys.jobs.runner import UnconfiguredRunner

    assert go(session_factory, storage, queued[1], UnconfiguredRunner()) is Outcome.FAILED
    assert (
        client.get(f"/api/v1/jobs/{queued[1]}").json()["error"]["category"]
        == "runner_not_configured"
    )


def test_transient_error_retries_then_succeeds(
    client: TestClient,
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued
    runner = FlakyRunner(failures=1)
    assert go(session_factory, storage, job_id, runner) is Outcome.RETRYING
    assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "QUEUED"
    assert go(session_factory, storage, job_id, runner) is Outcome.COMPLETED
    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert (job["status"], job["attempts"]) == ("COMPLETED", 2)
    assert count(session_factory, ExtractionRun) == 1  # failed attempt produced no run


def test_transient_errors_exhaust_attempts(
    client: TestClient,
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued
    runner = FlakyRunner(failures=99)
    assert go(session_factory, storage, job_id, runner, max_attempts=2) is Outcome.RETRYING
    assert go(session_factory, storage, job_id, runner, max_attempts=2) is Outcome.FAILED
    assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "FAILED"


def test_duplicate_delivery_creates_one_run(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued
    runner = StubRunner()
    assert go(session_factory, storage, job_id, runner) is Outcome.COMPLETED
    assert go(session_factory, storage, job_id, runner) is Outcome.SKIPPED
    assert go(session_factory, storage, job_id, runner) is Outcome.SKIPPED
    assert runner.calls == 1
    assert count(session_factory, ExtractionRun) == 1
    assert count(session_factory, JobAttempt) == 1
    assert count(session_factory, ExtractedField) == 2
    with session_factory() as s:
        assert s.scalar(select(ProcessingJob.status)) == "COMPLETED"


def test_concurrent_delivery_only_one_worker_runs(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued
    entered, release = threading.Event(), threading.Event()

    class Slow(StubRunner):
        def run(self, pdf_path: Path) -> PipelineOutput:
            entered.set()
            assert release.wait(10)
            return super().run(pdf_path)

    slow = Slow()
    results: list[Outcome] = []
    t = threading.Thread(target=lambda: results.append(go(session_factory, storage, job_id, slow)))
    t.start()
    assert entered.wait(10)
    # second delivery arrives while the first is mid-flight
    assert go(session_factory, storage, job_id, slow) is Outcome.SKIPPED
    release.set()
    t.join(10)
    assert results == [Outcome.COMPLETED]
    assert slow.calls == 1
    assert count(session_factory, ExtractionRun) == 1


def test_db_rejects_second_run_for_same_attempt(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, job_id = queued
    go(session_factory, storage, job_id, StubRunner())
    with session_factory() as s:
        attempt_id = s.scalars(select(JobAttempt.id)).one()
        s.add(
            ExtractionRun(
                id=new_id(),
                document_id=doc_id,
                job_attempt_id=attempt_id,
                pipeline_version="x",
                methods=["rule"],
                status="completed",
            )
        )
        with pytest.raises(IntegrityError):
            s.commit()


def test_illegal_transition_is_rejected_by_database_guard(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued
    go(session_factory, storage, job_id, StubRunner())
    with session_factory() as s:
        with pytest.raises(state.IllegalTransition):
            state.transition(s, job_id, state.PROCESSING)
        s.rollback()
        with pytest.raises(state.IllegalTransition):
            state.transition(s, job_id, state.QUEUED)
        assert s.scalar(select(ProcessingJob.status)) == "COMPLETED"


def test_cancel_requested_is_honoured_at_stage_boundary(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued
    with session_factory() as s:
        s.execute(update(ProcessingJob).values(cancel_requested=True))
        s.commit()
    assert go(session_factory, storage, job_id, StubRunner()) is Outcome.COMPLETED
    with session_factory() as s:
        assert s.scalar(select(ProcessingJob.status)) == "CANCELLED"


def test_sweeper_republishes_stale_queued_and_reclaims_expired_leases(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    def fresh(text: str) -> uuid.UUID:
        return uuid.UUID(upload(client, project_id, make_pdf(text)).json()["job_id"])

    stale, dead_worker, exhausted = fresh("a"), fresh("b"), fresh("c")
    sent = RecordingEnqueuer()
    # Fresh QUEUED jobs are left alone.
    report = sweep_stuck_jobs(session_factory, sent, queued_older_than=timedelta(minutes=5))
    assert (report.republished, report.reclaimed, sent.calls) == (0, 0, [])

    # Simulate two workers that claimed and died (no completion), one on its last attempt.
    from qurylys.jobs.service import claim_job

    with session_factory() as s:
        claim_job(s, dead_worker)
        attempt = claim_job(s, exhausted)
        assert attempt is not None
        s.execute(
            update(JobAttempt).values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        s.commit()

    later = datetime.now(UTC) + timedelta(minutes=10)
    report = sweep_stuck_jobs(
        session_factory, sent, queued_older_than=timedelta(minutes=5), max_attempts=1, now=later
    )
    # only `stale` is still QUEUED; both dead workers exhausted max_attempts=1 -> FAILED
    assert (report.republished, report.reclaimed, report.failed) == (1, 0, 2)
    assert sent.calls == [stale]

    with session_factory() as s:
        statuses = {j.id: j.status for j in s.scalars(select(ProcessingJob))}
        assert statuses[dead_worker] == statuses[exhausted] == "FAILED"
        assert (
            s.scalar(
                select(Document.status)
                .join(ProcessingJob, ProcessingJob.document_id == Document.id)
                .where(ProcessingJob.id == dead_worker)
            )
            == "PROCESSING_FAILED"
        )


def test_sweeper_requeues_when_attempts_left(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    from qurylys.jobs.service import claim_job

    job_id = uuid.UUID(upload(client, project_id, make_pdf("lease")).json()["job_id"])
    with session_factory() as s:
        claim_job(s, job_id)
        s.execute(
            update(JobAttempt).values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        s.commit()
    sent = RecordingEnqueuer()
    report = sweep_stuck_jobs(session_factory, sent, max_attempts=3)
    assert (report.reclaimed, report.failed) == (1, 0)
    assert sent.calls == [job_id]
    assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "QUEUED"
    assert go(session_factory, storage, job_id, StubRunner()) is Outcome.COMPLETED
    assert client.get(f"/api/v1/jobs/{job_id}").json()["attempts"] == 2


def test_job_scope_check_constraint(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as s:
        s.add(ProcessingJob(id=new_id(), scope="document", document_id=None))
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()
        s.add(ProcessingJob(id=new_id(), scope="project", document_id=None))
        s.commit()
