"""Celery task entrypoints. Logic lives in jobs.service."""

import uuid
from collections.abc import Callable
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.core import heartbeat, telemetry
from qurylys.core.config import get_settings
from qurylys.core.logging import bind_context
from qurylys.db.models import Document, JobAttempt, ProcessingJob
from qurylys.db.session import SessionLocal
from qurylys.jobs.celery_app import celery_app
from qurylys.jobs.runner import get_runner
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage

log = structlog.get_logger()


def _storage() -> LocalStorage:
    return LocalStorage(get_settings().storage_root)


def _bind_job_context(job_id: uuid.UUID) -> None:
    """Bind job_id / document_id / project_id so every later log line of this task carries them."""
    bind_context(job_id=str(job_id))
    try:
        with SessionLocal() as session:
            job = session.get(ProcessingJob, job_id)
            if job is None or job.document_id is None:
                return
            doc = session.get(Document, job.document_id)
            bind_context(
                document_id=str(job.document_id),
                project_id=str(doc.project_id) if doc is not None else None,
            )
    except Exception:  # context is best effort; never fail a job over a log field
        log.warning("job.context_bind_failed", job_id=str(job_id))


def _record_job_metrics(job_id: uuid.UUID, outcome: str) -> None:
    telemetry.incr("qurylys_job_runs_total", {"outcome": outcome})
    try:
        with SessionLocal() as session:
            timings = session.scalar(
                select(JobAttempt.stage_timings)
                .where(JobAttempt.job_id == job_id)
                .order_by(JobAttempt.attempt_no.desc())
                .limit(1)
            )
        for stage, ms in (timings or {}).items():
            if isinstance(ms, int | float):
                telemetry.observe("qurylys_job_stage_seconds", ms / 1000.0, {"stage": str(stage)})
    except Exception:
        log.warning("job.metrics_failed", job_id=str(job_id))


@celery_app.task(name="qurylys.process_document")  # type: ignore[untyped-decorator]
def process_document(job_id: str) -> str:
    settings = get_settings()
    job_uuid = uuid.UUID(job_id)
    _bind_job_context(job_uuid)
    outcome = run_job(
        job_uuid,
        session_factory=SessionLocal,
        storage=_storage(),
        runner=get_runner(),
        max_attempts=settings.job_max_attempts,
    )
    _record_job_metrics(job_uuid, outcome.value)
    log.info("job.finished", job_id=job_id, outcome=outcome.value)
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

    bind_context(document_id=document_id, run_id=extraction_run_id)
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
    log.info("index.finished", status=result.status)
    telemetry.incr("qurylys_index_runs_total", {"status": str(result.status)})
    return result.status


@celery_app.task(name="qurylys.sweep_unindexed_documents")  # type: ignore[untyped-decorator]
def sweep_unindexed_task() -> int:
    from qurylys.jobs.dispatch import enqueue_index_document
    from qurylys.retrieval.indexing import get_index_settings, sweep_unindexed

    if not get_index_settings().enabled:
        return 0
    enqueued = sweep_unindexed(SessionLocal, enqueue_index_document)
    log.info("sweeper.index_run", enqueued=enqueued)
    telemetry.incr("qurylys_sweeper_index_enqueued_total", by=enqueued)
    telemetry.set_timestamp("qurylys_sweeper_last_run_timestamp", {"sweeper": "index"})
    return enqueued


@celery_app.task(name="qurylys.sweep_stuck_jobs")  # type: ignore[untyped-decorator]
def sweep_stuck_jobs_task() -> dict[str, int]:
    """Optional Celery beat entry: schedule it every few minutes."""
    from qurylys.jobs.dispatch import enqueue_process_document
    from qurylys.jobs.service import sweep_stuck_jobs

    report = sweep_stuck_jobs(
        SessionLocal, enqueue_process_document, max_attempts=get_settings().job_max_attempts
    )
    counts = {
        "republished": report.republished,
        "reclaimed": report.reclaimed,
        "failed": report.failed,
    }
    log.info("sweeper.run", **counts)
    for kind, n in counts.items():
        if n:
            telemetry.incr("qurylys_sweeper_jobs_total", {"action": kind}, by=n)
    telemetry.set_timestamp("qurylys_sweeper_last_run_timestamp", {"sweeper": "jobs"})
    return counts


@celery_app.task(name="qurylys.purge_idempotency_records")  # type: ignore[untyped-decorator]
def purge_idempotency_records_task() -> int:
    """Hourly beat entry: delete idempotency records and long-expired publication leases."""
    from qurylys.db.dispatch import purge_expired_dispatch_leases
    from qurylys.db.maintenance import purge_idempotency_records

    purged = purge_idempotency_records(SessionLocal)
    leases = purge_expired_dispatch_leases(SessionLocal)  # expired > 1 day publication leases
    log.info("sweeper.purge_idempotency", purged=purged, dispatch_leases=leases)
    return purged


@celery_app.task(name="qurylys.heartbeat")  # type: ignore[untyped-decorator]
def heartbeat_task() -> bool:
    """Beat-scheduled on the control queue: proves beat -> broker -> control worker is alive."""
    return heartbeat.write_beat_heartbeat()


@celery_app.task(name="qurylys.review_start", acks_late=True)  # type: ignore[untyped-decorator]
def review_start_task(session_id: str) -> str:
    """Run a seeded review session to its first interrupt (validation + optional model step).

    Own task on the `research` (LLM-bound) queue: the API returns at once. Idempotent, so a
    redelivery after a worker loss continues from the last checkpoint.
    """
    from qurylys.agents.review_graph.start import run_start
    from qurylys.api.v1.reviews import get_review_runtime

    bind_context(review_session_id=session_id)
    result = run_start(get_review_runtime(), session_id)
    log.info("review.start_finished", session_id=session_id, result=result)
    return result
