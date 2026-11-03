"""Worker-side job execution. Pure functions over a session factory so tests need no Celery."""

import socket
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import structlog
from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qurylys.db.ids import new_id
from qurylys.db.models import (
    STAGE_NAMES,
    Document,
    DocumentPage,
    ExtractedField,
    ExtractionRun,
    FieldEvidence,
    JobAttempt,
    JobStage,
    ProcessingJob,
)
from qurylys.jobs import state
from qurylys.jobs.runner import (
    PermanentPipelineError,
    PipelineError,
    PipelineOutput,
    PipelineRunner,
    TransientPipelineError,
)
from qurylys.storage import Storage

log = structlog.get_logger()

SessionFactory = Callable[[], Session]


class Outcome(StrEnum):
    SKIPPED = "skipped"  # not claimable: duplicate delivery or already terminal
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    RETRYING = "retrying"
    DISCARDED = "discarded"  # zombie: attempt was reclaimed or superseded, results thrown away


# Hard task time limit is 1800 s (celery_app); the lease must outlive it.
LEASE = timedelta(seconds=2100)


def claim_job(session: Session, job_id: uuid.UUID) -> JobAttempt | None:
    """QUEUED|RETRYING -> PROCESSING plus the attempt (with a lease) in one transaction.

    Returns None when the job is not claimable (duplicate delivery, terminal, cancelled).
    """
    try:
        state.transition(session, job_id, state.PROCESSING)
    except state.IllegalTransition:
        session.rollback()
        return None
    attempt_no = (
        session.scalar(
            select(func.coalesce(func.max(JobAttempt.attempt_no), 0)).where(
                JobAttempt.job_id == job_id
            )
        )
        or 0
    ) + 1
    attempt = JobAttempt(
        id=new_id(),
        job_id=job_id,
        attempt_no=attempt_no,
        worker_id=socket.gethostname(),
        lease_expires_at=datetime.now(UTC) + LEASE,
    )
    session.add(attempt)
    session.commit()
    return attempt


def attempt_is_current(job_id: uuid.UUID, attempt_id: uuid.UUID) -> ColumnElement[bool]:
    """Zombie fence: the attempt is still running and is the job's latest attempt.

    The sweeper marks a reclaimed attempt `failed` and a re-claim creates a higher attempt_no,
    so a worker that outlived its lease fails this check in the final UPDATE ... WHERE.
    """
    latest = (
        select(func.max(JobAttempt.attempt_no)).where(JobAttempt.job_id == job_id).scalar_subquery()
    )
    return exists().where(
        JobAttempt.id == attempt_id,
        JobAttempt.job_id == job_id,
        JobAttempt.status == "running",
        JobAttempt.attempt_no == latest,
    )


def _lock_job(session: Session, job_id: uuid.UUID) -> None:
    """Serialize with the sweeper and concurrent workers on the job row until commit."""
    session.execute(
        select(ProcessingJob.id).where(ProcessingJob.id == job_id).with_for_update()
    ).one()


def _persist_results(
    session: Session, job: ProcessingJob, attempt: JobAttempt, output: PipelineOutput
) -> uuid.UUID:
    assert job.document_id is not None
    _lock_job(session, job.id)
    if not session.scalar(select(attempt_is_current(job.id, attempt.id))):
        raise state.IllegalTransition(None, "result-write by a non-current attempt")
    document = session.get_one(Document, job.document_id)
    status = "partial" if output.stage_errors else "completed"
    run = ExtractionRun(
        id=new_id(),
        document_id=document.id,
        job_attempt_id=attempt.id,
        pipeline_version=output.pipeline_version,
        methods=list(output.methods),
        status=status,
    )
    session.add(run)
    session.flush()  # unique(job_attempt_id) fires here on a duplicate run

    for p in output.pages:  # geometry is deterministic: keep rows from earlier jobs
        session.execute(
            pg_insert(DocumentPage)
            .values(
                id=new_id(),
                document_id=document.id,
                page_no=p.page_no,
                width=p.width,
                height=p.height,
                rotation=p.rotation,
                has_text_layer=p.has_text_layer,
                text_char_count=p.text_char_count,
                is_probably_scanned=p.is_probably_scanned,
            )
            .on_conflict_do_nothing(constraint="uq_document_page_document_id_page_no")
        )
    session.flush()
    page_ids = {
        no: pid
        for no, pid in session.execute(
            select(DocumentPage.page_no, DocumentPage.id).where(
                DocumentPage.document_id == document.id
            )
        )
    }

    for f in output.fields:
        fld = ExtractedField(
            id=new_id(),
            extraction_run_id=run.id,
            field_name=f.field_name,
            value_type=f.value_type,
            raw_value=f.raw_value,
            normalized_value=f.normalized_value,
            normalized_decimal=f.normalized_decimal,
            normalized_date=f.normalized_date,
            method=f.method,
            rule_id=f.rule_id,
            uncalibrated_confidence=f.uncalibrated_confidence,
            evidence_status=(
                "located" if f.evidence else ("unlocated" if f.found else "not_applicable")
            ),
        )
        session.add(fld)
        session.flush()
        for e in f.evidence:
            session.add(
                FieldEvidence(
                    id=new_id(),
                    extracted_field_id=fld.id,
                    document_page_id=page_ids[e.page_no],
                    bbox=list(e.bbox),
                    text_span=e.text_span,
                    char_start=e.char_start,
                    char_end=e.char_end,
                    source=e.source,
                )
            )

    document.page_count = len(output.pages) or document.page_count
    if output.doc_type != "unknown":  # never overwrite the uploaded type with "unknown"
        document.doc_type = output.doc_type
    if output.language != "unknown":
        document.language = output.language
    document.status = "PROCESSED"
    cursor = attempt.started_at
    for stage, ms in output.stage_timings.items():
        if stage not in STAGE_NAMES:
            continue  # unknown stage names stay only in attempt.stage_timings
        error = output.stage_errors.get(stage)
        session.add(
            JobStage(
                id=new_id(),
                job_id=job.id,
                attempt_no=attempt.attempt_no,
                stage=stage,
                status="failed" if error else "succeeded",
                started_at=cursor,
                finished_at=cursor + timedelta(milliseconds=ms),
                duration_ms=ms,
                error_code="stage_error" if error else None,
                error_detail=error,
            )
        )
        cursor += timedelta(milliseconds=ms)
    if job.cancel_requested:  # honoured at the stage boundary; results are kept
        final = state.CANCELLED
    elif output.stage_errors:
        final = state.PARTIALLY_COMPLETED
    else:
        final = state.COMPLETED
    # Fenced: the UPDATE matches only while this attempt is still the job's current one. The
    # attempt row is finalised after it, so the guard still sees status == "running".
    state.transition(
        session, job.id, final, guard=attempt_is_current(job.id, attempt.id), current_run_id=run.id
    )
    attempt.status = "partial" if output.stage_errors else "succeeded"
    attempt.stage_timings = dict(output.stage_timings)
    attempt.error = dict(output.stage_errors) or None
    attempt.finished_at = datetime.now(UTC)
    return run.id


def _fail(
    session: Session,
    job_id: uuid.UUID,
    attempt_id: uuid.UUID,
    err: PipelineError,
    *,
    retry: bool,
) -> Outcome:
    session.rollback()
    _lock_job(session, job_id)
    if not session.scalar(select(attempt_is_current(job_id, attempt_id))):
        session.rollback()
        log.warning("job.zombie_failure_discarded", job_id=str(job_id), attempt_id=str(attempt_id))
        return Outcome.DISCARDED
    attempt = session.get_one(JobAttempt, attempt_id)
    attempt.status = "failed"
    attempt.error = {"category": err.category, "message": err.message}
    attempt.finished_at = datetime.now(UTC)
    if retry:
        state.transition(
            session, job_id, state.RETRYING, error_category=err.category, error_message=err.message
        )
        state.transition(session, job_id, state.QUEUED)
        session.commit()
        return Outcome.RETRYING
    state.transition(
        session, job_id, state.FAILED, error_category=err.category, error_message=err.message
    )
    job = session.get_one(ProcessingJob, job_id)
    if job.document_id is not None:
        session.get_one(Document, job.document_id).status = "PROCESSING_FAILED"
    session.commit()
    return Outcome.FAILED


def run_job(
    job_id: uuid.UUID,
    *,
    session_factory: SessionFactory,
    storage: Storage,
    runner: PipelineRunner,
    max_attempts: int = 3,
) -> Outcome:
    """Execute one delivery of a job. Safe to call any number of times for the same job."""
    with session_factory() as session:
        attempt = claim_job(session, job_id)
        if attempt is None:
            log.info("job.duplicate_delivery", job_id=str(job_id))
            return Outcome.SKIPPED
        attempt_id, attempt_no = attempt.id, attempt.attempt_no
        job = session.get_one(ProcessingJob, job_id)
        assert job.document_id is not None
        document = session.get_one(Document, job.document_id)
        storage_key = document.storage_key
        session.commit()  # end the read transaction while the pipeline runs

    try:
        output = runner.run(storage.local_path("originals", storage_key))
    except PipelineError as exc:
        with session_factory() as session:
            retry = isinstance(exc, TransientPipelineError) and attempt_no < max_attempts
            return _fail(session, job_id, attempt_id, exc, retry=retry)
    except Exception as exc:  # unknown bug: fail loudly, never retry blindly
        log.exception("job.unexpected_error", job_id=str(job_id))
        err = PermanentPipelineError("internal", f"{type(exc).__name__}: {exc}")
        with session_factory() as session:
            return _fail(session, job_id, attempt_id, err, retry=False)

    with session_factory() as session:
        job = session.get_one(ProcessingJob, job_id)
        attempt = session.get_one(JobAttempt, attempt_id)
        try:
            _persist_results(session, job, attempt, output)
            session.commit()
        except state.IllegalTransition:
            # Zombie: lease reclaimed or a newer attempt owns the job. Discard, never overwrite.
            session.rollback()
            log.warning(
                "job.zombie_result_discarded",
                job_id=str(job_id),
                attempt_id=str(attempt_id),
                attempt_no=attempt_no,
            )
            return Outcome.DISCARDED
        except IntegrityError:
            # A run for this attempt already exists: another delivery won. Keep its result.
            session.rollback()
            log.warning("job.duplicate_run", job_id=str(job_id))
            return Outcome.SKIPPED
        except Exception as exc:
            log.exception("job.persist_failed", job_id=str(job_id))
            err = PermanentPipelineError("persist_error", f"{type(exc).__name__}: {exc}")
            return _fail(session, job_id, attempt_id, err, retry=False)
    return Outcome.PARTIAL if output.stage_errors else Outcome.COMPLETED


def heartbeat(session: Session, attempt_id: uuid.UUID) -> None:
    """Extend the lease of a running attempt."""
    attempt = session.get_one(JobAttempt, attempt_id)
    attempt.lease_expires_at = datetime.now(UTC) + LEASE
    session.commit()


@dataclass(frozen=True)
class SweepReport:
    republished: int
    reclaimed: int
    failed: int


def sweep_stuck_jobs(
    session_factory: SessionFactory,
    enqueue: Callable[[uuid.UUID], None],
    *,
    queued_older_than: timedelta = timedelta(minutes=5),
    max_attempts: int = 3,
    now: datetime | None = None,
) -> SweepReport:
    """Recover jobs the broker lost. Call periodically (cron or Celery beat).

    1. QUEUED for longer than `queued_older_than` and never claimed: publish again. Duplicate
       messages are harmless because the claim is atomic.
    2. PROCESSING whose latest attempt lease expired (worker died): mark the attempt failed,
       then RETRYING -> QUEUED and publish, or FAILED when attempts are exhausted.
    """
    now = now or datetime.now(UTC)
    republish: list[uuid.UUID] = []
    reclaimed = failed = 0
    with session_factory() as session:
        stale_queued = session.scalars(
            select(ProcessingJob.id).where(
                ProcessingJob.status == state.QUEUED,
                ProcessingJob.queued_at < now - queued_older_than,
            )
        ).all()
        republish.extend(stale_queued)

        expired = session.execute(
            select(JobAttempt, ProcessingJob)
            .join(ProcessingJob, ProcessingJob.id == JobAttempt.job_id)
            .where(
                ProcessingJob.status == state.PROCESSING,
                JobAttempt.status == "running",
                JobAttempt.lease_expires_at < now,
            )
        ).all()
        for attempt, job in expired:
            attempt.status = "failed"
            attempt.error = {"category": "lease_expired", "message": "worker lease expired"}
            attempt.finished_at = now
            try:
                if attempt.attempt_no < max_attempts:
                    state.transition(
                        session, job.id, state.RETRYING, error_category="lease_expired"
                    )
                    state.transition(session, job.id, state.QUEUED)
                    republish.append(job.id)
                    reclaimed += 1
                else:
                    state.transition(session, job.id, state.FAILED, error_category="lease_expired")
                    if job.document_id is not None:
                        session.get_one(Document, job.document_id).status = "PROCESSING_FAILED"
                    failed += 1
            except state.IllegalTransition:
                session.rollback()  # job moved on concurrently: nothing to reclaim
                continue
        session.commit()
    for job_id in republish:
        enqueue(job_id)
    return SweepReport(republished=len(republish) - reclaimed, reclaimed=reclaimed, failed=failed)
