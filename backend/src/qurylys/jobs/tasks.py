"""Celery task entrypoints. Logic lives in jobs.service."""

import uuid

from qurylys.core.config import get_settings
from qurylys.db.session import SessionLocal
from qurylys.jobs.celery_app import celery_app
from qurylys.jobs.runner import get_runner
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage


def _storage() -> LocalStorage:
    return LocalStorage(get_settings().storage_root)


@celery_app.task(name="qurylys.process_document")  # type: ignore[untyped-decorator]
def process_document(job_id: str) -> str:
    settings = get_settings()
    job_uuid = uuid.UUID(job_id)
    outcome = run_job(
        job_uuid,
        session_factory=SessionLocal,
        storage=_storage(),
        runner=get_runner(),
        max_attempts=settings.job_max_attempts,
    )
    if (
        outcome is Outcome.RETRYING
    ):  # job is QUEUED again in the DB; put a new message on the broker
        process_document.apply_async(args=[job_id], countdown=30)
    return outcome.value


@celery_app.task(name="qurylys.sweep_stuck_jobs")  # type: ignore[untyped-decorator]
def sweep_stuck_jobs_task() -> dict[str, int]:
    """Optional Celery beat entry: schedule it every few minutes."""
    from qurylys.jobs.dispatch import enqueue_process_document
    from qurylys.jobs.service import sweep_stuck_jobs

    report = sweep_stuck_jobs(
        SessionLocal, enqueue_process_document, max_attempts=get_settings().job_max_attempts
    )
    return {
        "republished": report.republished,
        "reclaimed": report.reclaimed,
        "failed": report.failed,
    }


@celery_app.task(name="qurylys.purge_idempotency_records")  # type: ignore[untyped-decorator]
def purge_idempotency_records_task() -> int:
    """Hourly beat entry: delete idempotency records past their retention window."""
    from qurylys.db.maintenance import purge_idempotency_records

    return purge_idempotency_records(SessionLocal)
