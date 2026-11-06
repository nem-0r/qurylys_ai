"""Upload pipeline (BP-02): validate while streaming, store, dedupe, create document + job."""

import contextlib
import hashlib
import re
import uuid
from collections.abc import Iterator
from typing import Any, BinaryIO

import structlog
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from qurylys.api.schemas import JobOut, UploadAccepted
from qurylys.core import telemetry
from qurylys.core.config import get_settings
from qurylys.core.errors import ApiProblem
from qurylys.db.audit import append_event, record_job_finished, record_upload_rejected
from qurylys.db.ids import new_id
from qurylys.db.models import Document, IdempotencyRecord, ProcessingJob, Project
from qurylys.db.project_inputs import lock_project_inputs
from qurylys.jobs import state
from qurylys.jobs.dispatch import Enqueuer
from qurylys.storage import ObjectTooLarge, Storage, StorageError

log = structlog.get_logger()

UPLOAD_DOC_TYPES = ("contract", "boq", "other")
CHUNK = 1024 * 1024
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_filename(name: str | None) -> str:
    """Display-only name: never used for storage paths."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = _CONTROL.sub("", base).strip()
    return base[:255] or "document.pdf"


def _chunks(head: bytes, rest: BinaryIO) -> Iterator[bytes]:
    yield head
    while chunk := rest.read(CHUNK):
        yield chunk


def _corrupt() -> ApiProblem:
    return ApiProblem(
        422,
        "corrupt-pdf",
        "Corrupt PDF",
        "File cannot be parsed as a PDF",
        code="E_CORRUPT_PDF",
    )


def _inspect_pdf(path: str) -> int:
    """Return page count or raise ApiProblem 422/415 (corrupt/encrypted/too hostile).

    Opening a PDF already runs native parser code, so with `pipeline_isolation` it happens in a
    limited child process (memory/CPU/wall clock); a crash or limit hit is reported as corrupt.
    """
    from qurylys.documents.inspect import inspect_pdf
    from qurylys.jobs.isolation import IsolationError, run_isolated

    settings = get_settings()
    try:
        if settings.pipeline_isolation:
            info = run_isolated(
                "inspect",
                path,
                memory_mb=settings.upload_inspect_memory_limit_mb,
                cpu_s=max(1, int(settings.upload_inspect_timeout_s)),
                wall_timeout_s=settings.upload_inspect_timeout_s,
            )
        else:
            info = inspect_pdf(path)
    except IsolationError as exc:
        log.warning("upload.inspect_limit", kind=exc.kind)
        raise _corrupt() from exc
    except Exception as exc:  # PyMuPDF raises several unrelated types for broken files
        raise _corrupt() from exc
    if info["encrypted"]:
        raise ApiProblem(
            415,
            "encrypted-pdf",
            "Encrypted PDF",
            "Password-protected PDFs are not supported",
            code="E_ENCRYPTED",
        )
    count = int(info["page_count"])
    if count < 1:
        raise ApiProblem(
            422, "corrupt-pdf", "Corrupt PDF", "PDF has no pages", code="E_CORRUPT_PDF"
        )
    return count


def _duplicate(existing_id: uuid.UUID) -> ApiProblem:
    return ApiProblem(
        409,
        "duplicate-document",
        "Duplicate document",
        "File already uploaded to this project",
        existing_document_id=str(existing_id),
        existing_id=str(existing_id),  # alias used by API_CONTRACTS.md
        code="E_DUPLICATE",
    )


IDEMPOTENCY_WAIT_MS = 10_000


def _claim_idempotency(
    session: Session, scope: str, key: str, request_hash: str
) -> dict[str, Any] | None:
    """Serialize requests that share an Idempotency-Key (finding #14).

    Inserts the idempotency row FIRST, inside the request transaction. A concurrent request with
    the same key blocks on the unique index until we commit (then it replays our response) or
    roll back (then it takes over). Waiting is bounded: past IDEMPOTENCY_WAIT_MS the caller gets
    409 `idempotency-in-progress` and may retry. Returns the stored body when the key was already
    answered, None when this request now owns the key (fill the body before committing).
    """
    session.execute(text(f"SET LOCAL lock_timeout = {int(IDEMPOTENCY_WAIT_MS)}"))
    stmt = (
        pg_insert(IdempotencyRecord)
        .values(
            id=new_id(),
            key=key,
            scope=scope,
            request_hash=request_hash,
            response_status=202,
            response_body={},
        )
        .on_conflict_do_nothing(constraint="uq_idempotency_record_scope_key")
        .returning(IdempotencyRecord.id)
    )
    try:
        claimed = session.execute(stmt).scalar_one_or_none()
    except DBAPIError as exc:
        session.rollback()
        if getattr(exc.orig, "sqlstate", None) == "55P03":  # lock_not_available
            raise ApiProblem(
                409,
                "idempotency-in-progress",
                "Request in progress",
                "A request with this Idempotency-Key is still being processed; retry shortly",
                code="E_IDEMPOTENCY_IN_PROGRESS",
            ) from exc
        raise
    if claimed is not None:
        return None
    record = session.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.scope == scope, IdempotencyRecord.key == key
        )
    )
    assert record is not None
    if record.request_hash != request_hash:
        raise ApiProblem(
            422,
            "idempotency-key-mismatch",
            "Idempotency key reused with a different request",
        )
    return record.response_body


def _store_idempotent_body(session: Session, scope: str, key: str, body: dict[str, Any]) -> None:
    session.execute(
        update(IdempotencyRecord)
        .where(IdempotencyRecord.scope == scope, IdempotencyRecord.key == key)
        .values(response_body=body)
    )


def _reserve_admission(session: Session) -> None:
    """Serialise the quota check with the insert that consumes it (until commit/rollback).

    The check-then-insert pair is not atomic without it: N concurrent requests all read "room
    left" and all insert. The lock is transaction-scoped, global (the job cap is global) and
    taken late, after the slow PDF inspection, so it is held only for a flush and a commit.
    """
    try:
        session.execute(text("SET LOCAL lock_timeout = 10000"))
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('qurylys:admission', 0))")
        )
    except DBAPIError as exc:
        session.rollback()
        if getattr(exc.orig, "sqlstate", None) == "55P03":
            raise _quota("server is busy admitting work, retry later") from exc
        raise


def _enforce_job_cap(session: Session) -> None:
    s = get_settings()
    if s.max_active_jobs:
        active = session.scalar(
            select(func.count())
            .select_from(ProcessingJob)
            .where(ProcessingJob.status.in_((state.QUEUED, state.PROCESSING, state.RETRYING)))
        )
        if (active or 0) >= s.max_active_jobs:
            raise _quota("processing queue is full, retry later")


def _enforce_quotas(session: Session, project_id: uuid.UUID, new_bytes: int) -> None:
    """Global/project caps so a stream of unique PDFs cannot fill disk or the queue (#9)."""
    s = get_settings()
    if s.max_documents_per_project:
        n = session.scalar(
            select(func.count()).select_from(Document).where(Document.project_id == project_id)
        )
        if (n or 0) >= s.max_documents_per_project:
            raise _quota("project document limit reached")
    if s.max_project_storage_bytes:
        used = session.scalar(
            select(func.coalesce(func.sum(Document.size_bytes), 0)).where(
                Document.project_id == project_id
            )
        )
        if int(used or 0) + new_bytes > s.max_project_storage_bytes:
            raise _quota("project storage quota exceeded")
    _enforce_job_cap(session)


def _quota(detail: str) -> ApiProblem:
    return ApiProblem(429, "quota-exceeded", "Quota exceeded", detail, code="E_QUOTA")


def upload_document(
    session: Session,
    storage: Storage,
    enqueue: Enqueuer,
    *,
    project_id: uuid.UUID,
    file: BinaryIO,
    filename: str | None,
    doc_type: str | None,
    idempotency_key: str | None,
    max_bytes: int,
) -> dict[str, Any]:
    try:
        return _upload_document(
            session,
            storage,
            enqueue,
            project_id=project_id,
            file=file,
            filename=filename,
            doc_type=doc_type,
            idempotency_key=idempotency_key,
            max_bytes=max_bytes,
        )
    except ApiProblem as exc:
        # A rejected request has no successful business transaction to attach to. Audit
        # independently, only for a known project; DB/logging failure never masks rejection.
        reasons = {
            "unsupported-media-type": "unsupported_format",
            "corrupt-pdf": "corrupt_pdf",
            "payload-too-large": "too_large",
            "storage-unavailable": "storage",
            "duplicate-document": "duplicate",
            "quota-exceeded": "quota",
            "validation-error": "invalid_request",
            "idempotency-conflict": "idempotency_conflict",
        }
        reason = reasons.get(exc.slug, "unavailable" if exc.status == 503 else "internal")
        telemetry.incr("qurylys_upload_rejections_total", {"reason": reason})
        try:
            session.rollback()
            with Session(bind=session.get_bind()) as audit_session:
                if audit_session.get(Project, project_id) is not None:
                    # Deduplicated per (project, reason, minute): bounded rows under abuse.
                    record_upload_rejected(audit_session, project_id, reason)
                    audit_session.commit()
        except Exception:
            with contextlib.suppress(Exception):
                log.warning("upload.rejection_audit_unavailable")
        raise


def _upload_document(
    session: Session,
    storage: Storage,
    enqueue: Enqueuer,
    *,
    project_id: uuid.UUID,
    file: BinaryIO,
    filename: str | None,
    doc_type: str | None,
    idempotency_key: str | None,
    max_bytes: int,
) -> dict[str, Any]:
    """Run BP-02 and return the 202 response body (replayed verbatim for a repeated key).

    Order: stream to temp (hash + size limit) -> duplicate check -> PDF opens -> move to final
    key -> insert document/job (QUEUED) + idempotency record -> commit -> publish.
    """
    if doc_type is not None and doc_type not in UPLOAD_DOC_TYPES:
        raise ApiProblem(
            422,
            "validation-error",
            "Validation error",
            f"doc_type must be one of {UPLOAD_DOC_TYPES}",
        )
    head = file.read(5)
    if head != b"%PDF-":
        raise ApiProblem(
            415,
            "unsupported-media-type",
            "Unsupported file type",
            "Only PDF files are accepted",
            code="E_UNSUPPORTED_FORMAT",
        )
    try:
        staged = storage.stage(_chunks(head, file), max_bytes=max_bytes)
    except ObjectTooLarge as exc:
        raise ApiProblem(
            413,
            "payload-too-large",
            "File too large",
            f"Upload exceeds {max_bytes} bytes",
            code="E_TOO_LARGE",
        ) from exc
    except StorageError as exc:
        log.error("upload.storage_failed", error=str(exc))
        raise ApiProblem(
            503, "storage-unavailable", "Storage unavailable", code="E_STORAGE"
        ) from exc

    doc_id = new_id()
    key = f"{project_id}/{doc_id}/original.pdf"
    promoted = False
    commit_started = False
    recovered = False
    try:
        scope = f"upload:{project_id}"
        request_hash = hashlib.sha256(f"{staged.sha256}|{doc_type or ''}".encode()).hexdigest()
        if idempotency_key:
            replay = _claim_idempotency(session, scope, idempotency_key, request_hash)
            if replay is not None:
                storage.discard(staged)
                return replay

        existing = session.scalar(
            select(Document.id).where(
                Document.project_id == project_id, Document.sha256 == staged.sha256
            )
        )
        if existing is not None:
            raise _duplicate(existing)

        _enforce_quotas(session, project_id, staged.size_bytes)
        page_count = _inspect_pdf(str(staged.path))
        _reserve_admission(session)  # the early check above is only a cheap pre-filter
        _enforce_quotas(session, project_id, staged.size_bytes)
        try:
            storage.promote(staged, "originals", key)
        except StorageError as exc:
            log.error("upload.storage_failed", error=str(exc))
            raise ApiProblem(
                503, "storage-unavailable", "Storage unavailable", code="E_STORAGE"
            ) from exc
        promoted = True

        lock_project_inputs(session, project_id)
        document = Document(
            id=doc_id,
            project_id=project_id,
            filename_original=sanitize_filename(filename),
            storage_key=key,
            sha256=staged.sha256,
            size_bytes=staged.size_bytes,
            doc_type=doc_type or "unknown",
            page_count=page_count,
        )
        job = ProcessingJob(id=new_id(), document_id=doc_id)
        try:
            session.add_all([document, job])
            session.flush()  # unique(project_id, sha256) fires here for a concurrent duplicate
            job = state.transition(session, job.id, state.QUEUED)
            body = UploadAccepted(
                document_id=doc_id,
                job_id=job.id,
                job=JobOut(
                    id=job.id,
                    document_id=doc_id,
                    kind=job.kind,
                    status=job.status,
                    attempts=0,
                    error=None,
                    stage_timings=None,
                    created_at=job.created_at,
                    finished_at=None,
                ),
            ).model_dump(mode="json")
            if idempotency_key:
                _store_idempotent_body(session, scope, idempotency_key, body)
            append_event(
                session,
                project_id=project_id,
                document_id=doc_id,
                job_id=job.id,
                event_type="document.uploaded",
                payload={
                    "sha256": staged.sha256,
                    "size_bytes": staged.size_bytes,
                    "doc_type": document.doc_type,
                    "page_count": page_count,
                },
            )
            commit_started = True
            session.commit()
            commit_started = False
        except IntegrityError as exc:
            commit_started = False  # PostgreSQL answered: the transaction was rolled back
            session.rollback()
            winner = session.scalar(
                select(Document.id).where(
                    Document.project_id == project_id, Document.sha256 == staged.sha256
                )
            )
            if winner is not None:
                raise _duplicate(winner) from exc
            raise
    except BaseException:
        try:
            session.rollback()
        except Exception:  # the connection is gone: nothing more to roll back
            log.warning("upload.rollback_failed", document_id=str(doc_id))
        storage.discard(staged)
        keep_blob = False
        if commit_started:
            # The COMMIT was sent but its answer never arrived: PostgreSQL may have applied it.
            # A positive probe can recover success. A negative snapshot cannot prove failure:
            # the original transaction may still commit after that SELECT. Retain promoted
            # originals on every uncertain outcome; safe orphan cleanup is a separate concern.
            keep_blob = True
            outcome = _commit_outcome(session, doc_id)
            if outcome is True:
                recovered = True  # the upload is committed: finish it instead of failing it
            else:
                log.warning("upload.uncertain_commit_original_retained", document_id=str(doc_id))
        if not recovered:
            if promoted and not keep_blob:  # compensating cleanup (BP-02 F5)
                storage.delete("originals", key)
            raise

    # QUEUED is committed before publishing, so a fast worker never sees PENDING. If publishing
    # fails the job stays QUEUED and the sweeper re-publishes it.
    try:
        enqueue(job.id)
    except Exception as exc:
        log.error("upload.enqueue_failed", job_id=str(job.id), error=str(exc))
    return body


def _document_row_exists(session: Session, document_id: uuid.UUID) -> bool:
    return (
        session.scalar(select(func.count()).select_from(Document).where(Document.id == document_id))
        or 0
    ) > 0


def _commit_outcome(session: Session, document_id: uuid.UUID) -> bool | None:
    """Observe presence after an ambiguous COMMIT; None means the probe itself failed.

    True proves committed success. False is only absence in this read's snapshot,
    never proof that the original transaction cannot commit later.
    """
    try:
        return _document_row_exists(session, document_id)
    except Exception as exc:
        log.error("upload.commit_outcome_unknown", document_id=str(document_id), error=str(exc))
        return None
    finally:
        with contextlib.suppress(Exception):  # best effort: the connection may be invalid
            session.rollback()


ACTIVE_JOB_STATUSES = (state.PENDING, state.QUEUED, state.PROCESSING, state.RETRYING)


def _active_conflict(active_id: uuid.UUID) -> ApiProblem:
    return ApiProblem(
        409,
        "job-active",
        "Job already active",
        "The document already has an active processing job",
        active_job_id=str(active_id),
        code="E_JOB_ACTIVE",
    )


def _active_job_id(session: Session, document_id: uuid.UUID) -> uuid.UUID | None:
    return session.scalar(
        select(ProcessingJob.id).where(
            ProcessingJob.document_id == document_id,
            ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
        )
    )


def start_job(
    session: Session,
    enqueue: Enqueuer,
    *,
    document_id: uuid.UUID,
    kind: str,
    methods: list[str],
    idempotency_key: str | None,
) -> dict[str, Any]:
    """Create a QUEUED process/reprocess job for a document and publish it. Returns the Job body.

    409 when the document already has an active job (also enforced by a partial unique index, so
    two concurrent requests cannot both win). Every job gets its own extraction_run when it
    finishes; earlier runs and reviews are never touched.
    """
    scope = f"{kind}:{document_id}"
    request_hash = hashlib.sha256(f"{kind}|{','.join(methods)}".encode()).hexdigest()
    if idempotency_key:
        replay = _claim_idempotency(session, scope, idempotency_key, request_hash)
        if replay is not None:
            return replay
    active = _active_job_id(session, document_id)
    if active is not None:
        session.rollback()  # releases the idempotency claim: nothing was answered
        raise _active_conflict(active)
    try:
        _reserve_admission(session)
        _enforce_job_cap(session)  # same queue limit as upload: process/reprocess may not bypass
    except ApiProblem:
        session.rollback()
        raise

    try:
        job = ProcessingJob(id=new_id(), document_id=document_id, kind=kind, methods=list(methods))
        session.add(job)
        session.flush()
        job = state.transition(session, job.id, state.QUEUED)
        body = JobOut(
            id=job.id,
            document_id=document_id,
            kind=job.kind,
            status=job.status,
            attempts=0,
            error=None,
            stage_timings=None,
            created_at=job.created_at,
            finished_at=None,
        ).model_dump(mode="json")
        if idempotency_key:
            _store_idempotent_body(session, scope, idempotency_key, body)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        winner = _active_job_id(session, document_id)
        if winner is not None:
            raise _active_conflict(winner) from exc
        raise
    try:
        enqueue(job.id)
    except Exception as exc:  # job stays QUEUED; the sweeper re-publishes it
        log.error("job.enqueue_failed", job_id=str(job.id), error=str(exc))
    return body


def cancel_job(session: Session, job_id: uuid.UUID) -> ProcessingJob:
    """QUEUED/RETRYING/PENDING -> CANCELLED now; PROCESSING -> cancel_requested (the worker
    honours it at the stage boundary, keeping its results); terminal -> 409."""
    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise ApiProblem(404, "not-found", "Job not found")
    if job.status in state.TERMINAL:
        raise ApiProblem(
            409, "job-terminal", "Job already finished", f"Job is {job.status}", code="E_TERMINAL"
        )
    try:
        job = state.transition(
            session,
            job_id,
            state.CANCELLED,
            guard=ProcessingJob.status.in_((state.PENDING, state.QUEUED, state.RETRYING)),
            cancel_requested=True,
        )
    except state.IllegalTransition:
        session.rollback()
        # A worker claimed it first. Flag it, unless it finished meanwhile.
        flagged = session.execute(
            update(ProcessingJob)
            .where(
                ProcessingJob.id == job_id,
                ProcessingJob.status.not_in(tuple(state.TERMINAL)),
            )
            .values(cancel_requested=True)
            .returning(ProcessingJob)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if flagged is None:
            session.rollback()
            current = session.get_one(ProcessingJob, job_id)
            raise ApiProblem(
                409,
                "job-terminal",
                "Job already finished",
                f"Job is {current.status}",
                code="E_TERMINAL",
            ) from None
        job = flagged
    if job.status == state.CANCELLED:
        record_job_finished(session, job)
    session.commit()
    return job
