"""Worker-side job execution. Pure functions over a session factory so tests need no Celery."""

import socket
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

import structlog
from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qurylys.core.table_coverage import COVERAGE_KEY
from qurylys.db.audit import record_job_finished
from qurylys.db.ids import new_id
from qurylys.db.models import (
    STAGE_NAMES,
    BoqLine,
    Document,
    DocumentPage,
    ExtractedField,
    ExtractionRun,
    FieldEvidence,
    JobAttempt,
    JobStage,
    ProcessingJob,
)
from qurylys.db.project_inputs import lock_project_inputs
from qurylys.document_processing.cancel import PipelineCancelled, cancel_scope
from qurylys.extraction.rules.boq import (
    lines_for_doc_type,
    numeric_range_note,
    reject_out_of_range,
)
from qurylys.jobs import state
from qurylys.jobs.runner import (
    PermanentPipelineError,
    PipelineError,
    PipelineOutput,
    PipelineRunner,
    TransientPipelineError,
    run_with_methods,
)
from qurylys.storage import LocalStorage, Storage, StorageError

log = structlog.get_logger()

SessionFactory = Callable[[], Session]


class Outcome(StrEnum):
    SKIPPED = "skipped"  # not claimable: duplicate delivery or already terminal
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    RETRYING = "retrying"
    DISCARDED = "discarded"  # zombie: attempt was reclaimed or superseded, results thrown away
    CANCELLED = "cancelled"  # cancel requested while the pipeline ran; partial work discarded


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


def _apply_boq_policy(output: PipelineOutput, doc_type: str) -> PipelineOutput:
    """Persist BoQ lines only where the document type warrants it; the rest is a stage note."""
    kept, note = lines_for_doc_type(output.boq_lines, doc_type)
    if note is None:
        return output
    notes = {**output.stage_notes, "tables": note}
    # tables-stage errors about BoQ rows that are now dropped (ranges, incomplete BoQ) go too
    errors = dict(output.stage_errors)
    if not kept and "tables" in errors:
        parts = [
            p
            for p in errors["tables"].split("; ")
            if not p.startswith(("numeric_out_of_range", "unsupported: scanned"))
        ]
        if parts:
            errors["tables"] = "; ".join(parts)
        else:
            del errors["tables"]
    return replace(output, boq_lines=kept, stage_notes=notes, stage_errors=errors)


def _guard_boq_numbers(output: PipelineOutput) -> PipelineOutput:
    """Validate every BoQ numeric against its column precision before any insert. A value the
    column cannot hold rejects that cell only (flagged, raw kept) and downgrades the job to
    PARTIALLY_COMPLETED via the ``tables`` stage error; no other line is lost."""
    checked = tuple(reject_out_of_range(ln) for ln in output.boq_lines)
    if all(a is b for a, b in zip(checked, output.boq_lines, strict=True)):
        return output
    errors = dict(output.stage_errors)
    note = numeric_range_note(checked)
    if note and note not in errors.get("tables", ""):
        errors["tables"] = "; ".join(filter(None, (errors.get("tables"), note)))
    return replace(output, boq_lines=checked, stage_errors=errors)


def _persist_results(
    session: Session, job: ProcessingJob, attempt: JobAttempt, output: PipelineOutput
) -> uuid.UUID:
    assert job.document_id is not None
    project_id = session.get_one(Document, job.document_id).project_id
    lock_project_inputs(session, project_id)
    _lock_job(session, job.id)
    # The ORM row was loaded before the lock: re-read it so a cancel that committed meanwhile is
    # seen here and the job cannot finish COMPLETED behind the user's back.
    session.refresh(job)
    if not session.scalar(select(attempt_is_current(job.id, attempt.id))):
        raise state.IllegalTransition(None, "result-write by a non-current attempt")
    document = session.get_one(Document, job.document_id)
    output = _guard_boq_numbers(output)  # unstorable numbers reject a cell, never the job
    status = "partial" if output.stage_errors else "completed"
    run = ExtractionRun(
        id=new_id(),
        document_id=document.id,
        job_attempt_id=attempt.id,
        pipeline_version=output.pipeline_version,
        methods=list(output.methods),
        status=status,
    )
    if output.llm_audit:
        audit = output.llm_audit
        run.provider = audit.get("provider")
        run.model_id = audit.get("model_id")
        run.model_version = audit.get("model_version")
        run.prompt_version = audit.get("prompt_version")
        run.params = audit.get("params")
        run.raw_output = audit.get("raw_output")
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
            flags=list(f.flags),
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

    for ln in output.boq_lines:
        session.add(
            BoqLine(
                id=new_id(),
                extraction_run_id=run.id,
                document_page_id=page_ids[ln.page_no],
                row_index=ln.row_index,
                row_kind=ln.row_kind,
                item_code=ln.item_code,
                description=ln.description,
                unit_raw=ln.unit_raw,
                unit_normalized=ln.unit_normalized,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=ln.line_total,
                quantity_raw=ln.quantity_raw,
                unit_price_raw=ln.unit_price_raw,
                line_total_raw=ln.line_total_raw,
                section=ln.section,
                method=ln.method,
                table_mode=ln.table_mode,
                parse_flags=list(ln.flags),
                row_bbox=[Decimal(repr(round(x, 2))) for x in ln.row_bbox],
                cells=ln.cells_json(),
            )
        )

    # Never shrink the real page count to the processed subset (truncation / page errors).
    document.page_count = (
        max(document.page_count or 0, getattr(output, "page_count", None) or 0, len(output.pages))
        or None
    )
    # Pages actually processed in this run (may be fewer than page_count when truncated).
    document.processed_page_count = len(output.pages)
    if output.doc_type != "unknown":  # never overwrite the uploaded type with "unknown"
        document.doc_type = output.doc_type
    if output.language != "unknown":
        document.language = output.language
    document.status = "PROCESSED"
    cursor = attempt.started_at
    # A stage that failed before it could be timed (e.g. LLM provider unavailable) still gets a row.
    timings = {**output.stage_timings}
    for st in (*output.stage_errors, *output.stage_notes):
        timings.setdefault(st, 0)
    for stage, ms in timings.items():
        if stage not in STAGE_NAMES:
            continue  # unknown stage names stay only in attempt.stage_timings
        error = output.stage_errors.get(stage)
        note = output.stage_notes.get(stage)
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
                error_detail=error or note,  # a note is informational: status stays succeeded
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
    record_job_finished(
        session,
        job,
        attempt_no=attempt.attempt_no,
        stages={
            name: "failed" if name in output.stage_errors else "succeeded"
            for name in timings
            if name in STAGE_NAMES
        },
    )
    attempt.stage_timings = dict(output.stage_timings)
    attempt.error = dict(output.stage_errors) or None
    if attempt.error and output.tables_coverage and "tables" in output.stage_errors:
        # structured companion of the human tables message (not a stage; readers skip the key)
        attempt.error = {**attempt.error, COVERAGE_KEY: output.tables_coverage}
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
    record_job_finished(session, job, attempt_no=attempt.attempt_no)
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
        doc_type = document.doc_type
        methods = tuple(job.methods or ["rule"])
        session.commit()  # end the read transaction while the pipeline runs

    try:
        if isinstance(storage, LocalStorage):
            try:
                storage.check_capacity()
            except StorageError as exc:
                raise TransientPipelineError(
                    "storage_capacity", "Storage capacity unavailable"
                ) from exc
        with cancel_scope(_cancel_check(session_factory, job_id)):
            output = run_with_methods(runner, storage.local_path("originals", storage_key), methods)
    except PipelineCancelled:
        with session_factory() as session:
            return _finish_cancelled(session, job_id, attempt_id)
    except PipelineError as exc:
        with session_factory() as session:
            retry = isinstance(exc, TransientPipelineError) and attempt_no < max_attempts
            return _fail(session, job_id, attempt_id, exc, retry=retry)
    except Exception as exc:  # unknown bug: fail loudly, never retry blindly
        log.exception("job.unexpected_error", job_id=str(job_id))
        # Exception text can embed SQL parameters / document text: type only (finding #11).
        err = PermanentPipelineError("internal", f"unexpected {type(exc).__name__}")
        with session_factory() as session:
            return _fail(session, job_id, attempt_id, err, retry=False)

    output = _guard_boq_numbers(
        _apply_boq_policy(output, doc_type)
    )  # unstorable numbers reject a cell, never the job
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
        except IntegrityError as exc:
            session.rollback()
            if _constraint_name(exc) == DUPLICATE_RUN_CONSTRAINT:
                # A run for this attempt already exists: another delivery won. Keep its result.
                log.warning("job.duplicate_run", job_id=str(job_id))
                return Outcome.SKIPPED
            # FK / CHECK / any other unique: a real persistence failure, never a duplicate.
            log.error(
                "job.persist_integrity_error",
                job_id=str(job_id),
                constraint=_constraint_name(exc),
            )
            err = PermanentPipelineError("persist_error", "integrity error while saving results")
            return _fail(session, job_id, attempt_id, err, retry=False)
        except Exception as exc:
            log.error("job.persist_failed", job_id=str(job_id), exc_type=type(exc).__name__)
            err = PermanentPipelineError("persist_error", f"{type(exc).__name__} while saving")
            return _fail(session, job_id, attempt_id, err, retry=False)
    return Outcome.PARTIAL if output.stage_errors else Outcome.COMPLETED


DUPLICATE_RUN_CONSTRAINT = "uq_extraction_run_job_attempt_id"


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _cancel_check(session_factory: SessionFactory, job_id: uuid.UUID) -> Callable[[], bool]:
    """DB-backed cancel poll, throttled so per-page calls cost at most one query per second."""
    last = [0.0, False]

    def check() -> bool:
        if last[1]:
            return True
        now = time.monotonic()
        if now - last[0] < 1.0:
            return False
        last[0] = now
        with session_factory() as session:
            last[1] = bool(
                session.scalar(
                    select(ProcessingJob.cancel_requested).where(ProcessingJob.id == job_id)
                )
            )
        return bool(last[1])

    return check


def _finish_cancelled(session: Session, job_id: uuid.UUID, attempt_id: uuid.UUID) -> Outcome:
    """Cancel observed mid-pipeline: finish the job CANCELLED, fenced by the current attempt."""
    session.rollback()
    _lock_job(session, job_id)
    if not session.scalar(select(attempt_is_current(job_id, attempt_id))):
        session.rollback()
        return Outcome.DISCARDED
    try:  # fenced UPDATE first: the guard still needs the attempt to be "running"
        state.transition(
            session, job_id, state.CANCELLED, guard=attempt_is_current(job_id, attempt_id)
        )
    except state.IllegalTransition:
        session.rollback()
        return Outcome.DISCARDED
    attempt = session.get_one(JobAttempt, attempt_id)
    attempt.status = "failed"
    attempt.error = {"category": "cancelled", "message": "cancelled by user"}
    attempt.finished_at = datetime.now(UTC)
    record_job_finished(
        session, session.get_one(ProcessingJob, job_id), attempt_no=attempt.attempt_no
    )
    session.commit()
    return Outcome.CANCELLED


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
        # Lock order everywhere is job row first, then attempt rows (same as _fail/_persist).
        # SKIP LOCKED: a job a worker or another sweeper is touching right now is left alone.
        stale_queued = session.scalars(
            select(ProcessingJob.id)
            .where(
                ProcessingJob.status == state.QUEUED,
                ProcessingJob.queued_at < now - queued_older_than,
            )
            .with_for_update(skip_locked=True)
        ).all()
        republish.extend(stale_queued)

        processing = session.scalars(
            select(ProcessingJob)
            .where(
                ProcessingJob.status == state.PROCESSING,
                exists().where(
                    JobAttempt.job_id == ProcessingJob.id,
                    JobAttempt.status == "running",
                    JobAttempt.lease_expires_at < now,
                ),
            )
            .with_for_update(skip_locked=True)
        ).all()
        for job in processing:
            # Fencing: re-read the CURRENT attempt under the job lock. A newer attempt with a
            # live lease (job was re-claimed since the candidate query) is never touched.
            attempt = session.scalar(
                select(JobAttempt)
                .where(JobAttempt.job_id == job.id)
                .order_by(JobAttempt.attempt_no.desc())
                .limit(1)
            )
            if (
                attempt is None
                or attempt.status != "running"
                or attempt.lease_expires_at is None
                or attempt.lease_expires_at >= now
            ):
                continue
            try:
                with session.begin_nested():  # savepoint: one bad job must not undo the others
                    attempt.status = "failed"
                    attempt.error = {
                        "category": "lease_expired",
                        "message": "worker lease expired",
                    }
                    attempt.finished_at = now
                    session.flush()
                    if attempt.attempt_no < max_attempts:
                        state.transition(
                            session, job.id, state.RETRYING, error_category="lease_expired"
                        )
                        state.transition(session, job.id, state.QUEUED)
                        republish.append(job.id)
                        reclaimed += 1
                    else:
                        state.transition(
                            session, job.id, state.FAILED, error_category="lease_expired"
                        )
                        if job.document_id is not None:
                            session.get_one(Document, job.document_id).status = "PROCESSING_FAILED"
                        record_job_finished(session, job, attempt_no=attempt.attempt_no)
                        failed += 1
            except state.IllegalTransition:
                continue  # job moved on concurrently: nothing to reclaim
        session.commit()
    for job_id in republish:
        enqueue(job_id)
    return SweepReport(republished=len(republish) - reclaimed, reclaimed=reclaimed, failed=failed)
