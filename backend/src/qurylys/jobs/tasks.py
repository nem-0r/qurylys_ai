"""Celery task entrypoints. Logic lives in jobs.service."""

import uuid
from collections.abc import Callable
from typing import Any

import structlog
from sqlalchemy.orm import Session

from qurylys.core.config import get_settings
from qurylys.db.models import ProcessingJob
from qurylys.db.session import SessionLocal
from qurylys.jobs.celery_app import celery_app
from qurylys.jobs.runner import get_runner
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage

log = structlog.get_logger()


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
    if outcome in (Outcome.COMPLETED, Outcome.PARTIAL):
        enqueue_index_after_processing(job_uuid)
    return outcome.value


def enqueue_index_after_processing(
    job_id: uuid.UUID, session_factory: Callable[[], Session] = SessionLocal
) -> bool:
    """Separate task (own process time, E5 loaded here and never in the pipeline child). A
    failure to enqueue is logged only: the sweeper re-enqueues unindexed documents."""
    from qurylys.jobs import dispatch
    from qurylys.retrieval.indexing import get_index_settings

    if not get_index_settings().enabled:
        return False
    try:
        with session_factory() as session:
            job = session.get(ProcessingJob, job_id)
            if job is None or job.document_id is None or job.current_run_id is None:
                return False
            document_id, run_id = job.document_id, job.current_run_id
        dispatch.enqueue_index_document(document_id, run_id)
    except Exception as exc:
        log.error("index.enqueue_failed", job_id=str(job_id), error=str(exc))
        return False
    return True


@celery_app.task(  # type: ignore[untyped-decorator]
    name="qurylys.index_document", bind=True, max_retries=3, acks_late=True
)
def index_document_task(self: Any, document_id: str, extraction_run_id: str) -> str:
    from qurylys.retrieval.indexing import get_embedder, get_index, index_document

    try:
        result = index_document(
            uuid.UUID(document_id),
            uuid.UUID(extraction_run_id),
            session_factory=SessionLocal,
            storage=_storage(),
            index=get_index(),
            embedder=get_embedder(),
        )
    except Exception as exc:  # state is already "failed"; retry transient infra errors
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1)) from exc
    return result.status


@celery_app.task(name="qurylys.sweep_unindexed_documents")  # type: ignore[untyped-decorator]
def sweep_unindexed_task() -> int:
    from qurylys.jobs.dispatch import enqueue_index_document
    from qurylys.retrieval.indexing import get_index_settings, sweep_unindexed

    if not get_index_settings().enabled:
        return 0
    return sweep_unindexed(SessionLocal, enqueue_index_document)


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
