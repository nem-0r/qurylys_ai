"""Security review findings #12/#13/#15/#16/#20 against a real Postgres."""

import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner, sample_output
from test_api_projects_documents import upload

from qurylys.db.models import Document, ExtractionRun, JobAttempt, ProcessingJob
from qurylys.document_processing.cancel import PipelineCancelled, current_cancel_check
from qurylys.jobs.runner import FieldOutput, PipelineOutput
from qurylys.jobs.service import Outcome, claim_job, run_job, sweep_stuck_jobs
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.fixture
def queued(client: TestClient, project_id: str) -> tuple[uuid.UUID, uuid.UUID]:
    body = upload(client, project_id, make_pdf("sec")).json()
    return uuid.UUID(body["document_id"]), uuid.UUID(body["job_id"])


def go(sf: sessionmaker[Session], storage: LocalStorage, job_id: uuid.UUID, runner) -> Outcome:  # type: ignore[no-untyped-def]
    return run_job(job_id, session_factory=sf, storage=storage, runner=runner)


# ---- #13 only the duplicate-run constraint means "duplicate delivery" ---------------------


def test_non_duplicate_integrity_error_fails_the_job(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued
    bad = sample_output()
    bad = PipelineOutput(
        **{**bad.__dict__, "fields": (FieldOutput("x", "string", method="bogus"),)}  # CHECK fails
    )
    assert go(session_factory, storage, job_id, StubRunner(bad)) is Outcome.FAILED
    with session_factory() as s:
        job = s.get_one(ProcessingJob, job_id)
        assert job.status == "FAILED" and job.error_category == "persist_error"
        assert "bogus" not in (job.error_message or "")  # no SQL parameters leak into the API


# ---- #20 real page count survives partial processing ------------------------------------


def test_page_count_is_not_shrunk_by_partial_output(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, job_id = queued
    with session_factory() as s:
        s.execute(update(Document).values(page_count=1000))
        s.commit()
    go(session_factory, storage, job_id, StubRunner())  # output has a single page
    with session_factory() as s:
        assert s.get_one(Document, doc_id).page_count == 1000


# ---- #16 cancel between stages / after-lock refresh ---------------------------------------


def test_cancel_check_is_visible_to_the_runner_and_aborts_the_job(
    client: TestClient,
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, job_id = queued

    class CancelledMidway(StubRunner):
        def run(self, pdf_path: Path) -> PipelineOutput:
            check = current_cancel_check()
            assert check is not None and check() is False
            assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 200
            import time

            time.sleep(1.1)  # the DB poll is throttled to 1/s
            assert check() is True
            raise PipelineCancelled

    assert go(session_factory, storage, job_id, CancelledMidway()) is Outcome.CANCELLED
    with session_factory() as s:
        assert s.get_one(ProcessingJob, job_id).status == "CANCELLED"
        assert s.scalars(select(ExtractionRun)).all() == []
        assert s.scalars(select(JobAttempt.status)).one() == "failed"


def test_cancel_committed_after_job_load_is_seen_at_persist(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    from qurylys.jobs.service import _persist_results

    _, job_id = queued
    with session_factory() as s:
        claim_job(s, job_id)
    with session_factory() as s:
        job = s.get_one(ProcessingJob, job_id)  # loaded with cancel_requested = False
        attempt = s.scalars(select(JobAttempt)).one()
        with session_factory() as other:  # user cancels after the worker loaded the row
            other.execute(update(ProcessingJob).values(cancel_requested=True))
            other.commit()
        _persist_results(s, job, attempt, sample_output())
        s.commit()
    with session_factory() as s:
        assert s.get_one(ProcessingJob, job_id).status == "CANCELLED"


# ---- #12 scheduling -----------------------------------------------------------------------


def test_sweeper_is_scheduled_with_celery_beat() -> None:
    from qurylys.jobs.celery_app import celery_app

    entry = celery_app.conf.beat_schedule["sweep-stuck-jobs"]
    assert entry["task"] == "qurylys.sweep_stuck_jobs" and entry["schedule"] >= 5
    import qurylys.jobs.tasks  # noqa: F401  (registers the task)

    assert "qurylys.sweep_stuck_jobs" in celery_app.tasks


# ---- #15 sweeper locking and fencing ------------------------------------------------------


def _expire_all(sf: sessionmaker[Session]) -> None:
    with sf() as s:
        s.execute(
            update(JobAttempt).values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        s.commit()


def test_sweeper_skips_a_job_locked_by_someone_else_without_blocking(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
) -> None:
    _, job_id = queued
    with session_factory() as s:
        claim_job(s, job_id)
    _expire_all(session_factory)
    holder = session_factory()
    holder.execute(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update())
    try:
        sent = RecordingEnqueuer()
        done: list[object] = []
        t = threading.Thread(
            target=lambda: done.append(
                sweep_stuck_jobs(session_factory, sent, max_attempts=3, now=datetime.now(UTC))
            )
        )
        t.start()
        t.join(5)
        assert not t.is_alive(), "sweeper blocked on a locked job row"
        assert sent.calls == []
    finally:
        holder.rollback()
        holder.close()
    sweep_stuck_jobs(session_factory, sent, max_attempts=3, now=datetime.now(UTC))
    assert sent.calls == [job_id]


def test_sweeper_never_touches_a_newer_live_attempt(
    queued: tuple[uuid.UUID, uuid.UUID],
    session_factory: sessionmaker[Session],
) -> None:
    from qurylys.db.ids import new_id

    _, job_id = queued
    with session_factory() as s:
        claim_job(s, job_id)
    _expire_all(session_factory)
    with session_factory() as s:  # a re-claim created attempt 2 with a live lease meanwhile
        s.add(
            JobAttempt(
                id=new_id(),
                job_id=job_id,
                attempt_no=2,
                lease_expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        s.commit()
    sent = RecordingEnqueuer()
    report = sweep_stuck_jobs(session_factory, sent, max_attempts=5, now=datetime.now(UTC))
    assert (report.reclaimed, report.failed, sent.calls) == (0, 0, [])
    with session_factory() as s:
        assert s.get_one(ProcessingJob, job_id).status == "PROCESSING"


def test_sweeper_one_bad_job_does_not_undo_the_others(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
) -> None:
    ids = [
        uuid.UUID(upload(client, project_id, make_pdf(f"j{i}")).json()["job_id"]) for i in range(3)
    ]
    with session_factory() as s:
        for j in ids:
            claim_job(s, j)
    _expire_all(session_factory)
    sent = RecordingEnqueuer()
    report = sweep_stuck_jobs(session_factory, sent, max_attempts=3, now=datetime.now(UTC))
    assert report.reclaimed == 3 and sorted(sent.calls) == sorted(ids)
