"""Upload pipeline (BP-02): validate while streaming, store, dedupe, create document + job."""

import hashlib
import re
import uuid
from collections.abc import Iterator
from typing import Any, BinaryIO

import pymupdf
import structlog
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.schemas import JobOut, UploadAccepted
from qurylys.db.ids import new_id
from qurylys.db.models import Document, IdempotencyRecord, ProcessingJob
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


def _inspect_pdf(path: str) -> int:
    """Return page count or raise ApiProblem 422 (corrupt/encrypted)."""
    try:
        with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
            if pdf.needs_pass or pdf.is_encrypted:
                raise ApiProblem(
                    415,
                    "encrypted-pdf",
                    "Encrypted PDF",
                    "Password-protected PDFs are not supported",
                    code="E_ENCRYPTED",
                )
            count = int(pdf.page_count)
    except ApiProblem:
        raise
    except Exception as exc:  # PyMuPDF raises several unrelated types for broken files
        raise ApiProblem(
            422,
            "corrupt-pdf",
            "Corrupt PDF",
            "File cannot be parsed as a PDF",
            code="E_CORRUPT_PDF",
        ) from exc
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


def _replay_or_conflict(
    session: Session, scope: str, key: str, request_hash: str
) -> dict[str, Any] | None:
    record = session.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.scope == scope, IdempotencyRecord.key == key
        )
    )
    if record is None:
        return None
    if record.request_hash != request_hash:
        raise ApiProblem(
            422,
            "idempotency-key-mismatch",
            "Idempotency key reused with a different request",
        )
    return record.response_body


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
    try:
        scope = f"upload:{project_id}"
        request_hash = hashlib.sha256(f"{staged.sha256}|{doc_type or ''}".encode()).hexdigest()
        if idempotency_key:
            replay = _replay_or_conflict(session, scope, idempotency_key, request_hash)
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

        page_count = _inspect_pdf(str(staged.path))
        try:
            storage.promote(staged, "originals", key)
        except StorageError as exc:
            log.error("upload.storage_failed", error=str(exc))
            raise ApiProblem(
                503, "storage-unavailable", "Storage unavailable", code="E_STORAGE"
            ) from exc
        promoted = True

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
        session.add_all([document, job])
        session.flush()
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
            session.add(
                IdempotencyRecord(
                    key=idempotency_key,
                    scope=scope,
                    request_hash=request_hash,
                    response_status=202,
                    response_body=body,
                )
            )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            winner = session.scalar(
                select(Document.id).where(
                    Document.project_id == project_id, Document.sha256 == staged.sha256
                )
            )
            if winner is not None:
                raise _duplicate(winner) from exc
            if idempotency_key:  # concurrent request with the same key won
                replay = _replay_or_conflict(session, scope, idempotency_key, request_hash)
                if replay is not None:
                    storage.delete("originals", key)
                    promoted = False
                    return replay
            raise
    except BaseException:
        session.rollback()
        storage.discard(staged)
        if promoted:  # compensating cleanup (BP-02 F5): no orphan blob without a row
            storage.delete("originals", key)
        raise

    # QUEUED is committed before publishing, so a fast worker never sees PENDING. If publishing
    # fails the job stays QUEUED and the sweeper re-publishes it.
    try:
        enqueue(job.id)
    except Exception as exc:
        log.error("upload.enqueue_failed", job_id=str(job.id), error=str(exc))
    return body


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
        replay = _replay_or_conflict(session, scope, idempotency_key, request_hash)
        if replay is not None:
            return replay
    active = _active_job_id(session, document_id)
    if active is not None:
        raise _active_conflict(active)

    try:
        job = ProcessingJob(id=new_id(), document_id=document_id, kind=kind)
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
            session.add(
                IdempotencyRecord(
                    key=idempotency_key,
                    scope=scope,
                    request_hash=request_hash,
                    response_status=202,
                    response_body=body,
                )
            )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        winner = _active_job_id(session, document_id)
        if winner is not None:
            raise _active_conflict(winner) from exc
        if idempotency_key:
            replay = _replay_or_conflict(session, scope, idempotency_key, request_hash)
            if replay is not None:
                return replay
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
    session.commit()
    return job
