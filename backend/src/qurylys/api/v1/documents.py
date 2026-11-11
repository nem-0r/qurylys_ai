import uuid
from collections.abc import Sequence
from contextlib import suppress
from typing import Annotated, Any, Literal, cast

import structlog
from fastapi import APIRouter, Depends, File, Form, Header, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, selectinload

from qurylys.api.deps import get_enqueuer, get_storage
from qurylys.api.errors import ApiProblem
from qurylys.api.limits import heavy_slot
from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.api.schemas import (
    DocumentOut,
    EvidenceOut,
    FieldOut,
    FieldsOut,
    JobOut,
    LatestJobOut,
    Page,
    PageOut,
    ReviewCreate,
    ReviewOut,
    ReviewReceiptOut,
    ReviewValidationOut,
    UploadAccepted,
)
from qurylys.api.v1.jobs import jobs_out
from qurylys.api.v1.projects import get_project_or_404
from qurylys.core.config import get_settings
from qurylys.db.models import (
    Document,
    DocumentPage,
    ExtractedField,
    ExtractionRun,
    FieldEvidence,
    FieldReview,
    ProcessingJob,
    Project,
)
from qurylys.db.session import get_db
from qurylys.documents import review as review_service
from qurylys.documents.service import start_job, upload_document
from qurylys.inference.endpoint import base_url_is_local
from qurylys.jobs.dispatch import Enqueuer
from qurylys.storage import Storage
from qurylys.validation import service as validation_service

log = structlog.get_logger()

REVIEWS_INLINE_CAP = 20  # newest reviews embedded per field; older ones via the paged endpoint

router = APIRouter(tags=["documents"])
Db = Annotated[Session, Depends(get_db)]


def get_document_or_404(db: Session, document_id: uuid.UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise ApiProblem(404, "not-found", "Document not found")
    return document


def documents_out(db: Session, docs: Sequence[Document]) -> list[DocumentOut]:
    """Serialize documents with their newest job in ONE extra query (no query per row)."""
    latest: dict[uuid.UUID, LatestJobOut] = {}
    if docs:
        for job in db.scalars(
            select(ProcessingJob)
            .where(ProcessingJob.document_id.in_([d.id for d in docs]))
            .order_by(
                ProcessingJob.document_id,
                ProcessingJob.created_at.desc(),
                ProcessingJob.id.desc(),
            )
            .ext(distinct_on(ProcessingJob.document_id))
        ):
            if job.document_id is not None:
                latest[job.document_id] = LatestJobOut(
                    id=job.id, kind=job.kind, status=job.status, finished_at=job.finished_at
                )
    return [
        DocumentOut.model_validate(d).model_copy(update={"latest_job": latest.get(d.id)})
        for d in docs
    ]


@router.post("/projects/{project_id}/documents", status_code=202, response_model=UploadAccepted)
def upload(
    project_id: uuid.UUID,
    response: Response,
    db: Db,
    storage: Annotated[Storage, Depends(get_storage)],
    enqueue: Annotated[Enqueuer, Depends(get_enqueuer)],
    file: Annotated[UploadFile, File()],
    doc_type: Annotated[str | None, Form()] = None,
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> UploadAccepted:
    get_project_or_404(db, project_id)
    settings = get_settings()
    with heavy_slot("upload", settings.max_concurrent_uploads):
        body = upload_document(
            db,
            storage,
            enqueue,
            project_id=project_id,
            file=file.file,
            filename=file.filename,
            doc_type=doc_type,
            idempotency_key=idempotency_key,
            max_bytes=settings.max_upload_bytes,
        )
    response.headers["Location"] = f"/api/v1/jobs/{body['job_id']}"
    return UploadAccepted.model_validate(body)


@router.get("/projects/{project_id}/documents", response_model=Page[DocumentOut])
def list_documents(
    project_id: uuid.UUID, db: Db, limit: Limit = 50, cursor: Cursor = None
) -> Page[DocumentOut]:
    get_project_or_404(db, project_id)
    rows, nxt = paginate(
        db,
        select(Document).where(Document.project_id == project_id),
        Document.created_at,
        Document.id,
        limit,
        cursor,
    )
    return Page(items=documents_out(db, rows), next_cursor=nxt)


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, db: Db) -> DocumentOut:
    return documents_out(db, [get_document_or_404(db, document_id)])[0]


@router.get("/documents/{document_id}/file")
def get_file(
    document_id: uuid.UUID,
    request: Request,
    db: Db,
    storage: Annotated[Storage, Depends(get_storage)],
) -> Response:
    document = get_document_or_404(db, document_id)
    etag = f'"{document.sha256}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    if not storage.exists("originals", document.storage_key):
        raise ApiProblem(404, "file-missing", "Original file missing", code="E_INTEGRITY")
    return FileResponse(
        storage.local_path("originals", document.storage_key),
        media_type="application/pdf",
        headers={
            "Content-Disposition": "inline",
            "ETag": etag,
            "Cache-Control": "private, max-age=0, must-revalidate",
        },
    )


@router.get("/documents/{document_id}/pages", response_model=list[PageOut])
def get_pages(document_id: uuid.UUID, db: Db) -> list[PageOut]:
    get_document_or_404(db, document_id)
    pages = db.scalars(
        select(DocumentPage)
        .where(DocumentPage.document_id == document_id)
        .order_by(DocumentPage.page_no)
    )
    return [
        PageOut(
            page_no=p.page_no,
            width=float(p.width),
            height=float(p.height),
            rotation=p.rotation,
            has_text_layer=p.has_text_layer,
            is_probably_scanned=p.is_probably_scanned,
        )
        for p in pages
    ]


def _start(
    db: Session,
    enqueue: Enqueuer,
    response: Response,
    document_id: uuid.UUID,
    kind: str,
    methods: list[str],
    idempotency_key: str | None,
) -> JobOut:
    get_document_or_404(db, document_id)
    body = start_job(
        db,
        enqueue,
        document_id=document_id,
        kind=kind,
        methods=methods,
        idempotency_key=idempotency_key,
    )
    response.headers["Location"] = f"/api/v1/jobs/{body['id']}"
    return JobOut.model_validate(body)


@router.post("/documents/{document_id}/process", status_code=202, response_model=JobOut)
def process(
    document_id: uuid.UUID,
    response: Response,
    db: Db,
    enqueue: Annotated[Enqueuer, Depends(get_enqueuer)],
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> JobOut:
    return _start(db, enqueue, response, document_id, "process", ["rule"], idempotency_key)


class ReprocessBody(BaseModel):
    """`rule` always runs; `llm` adds the fallback for fields the rules left not_found."""

    methods: list[Literal["rule", "llm"]] = Field(default=["rule"], min_length=1)
    provider: str | None = None


def _validated_methods(methods: Sequence[str], db: Session, document: Document) -> list[str]:
    unique = list(dict.fromkeys(methods))
    if "rule" not in unique:
        raise ApiProblem(
            422, "validation-error", "Validation error", "'rule' is required: it always runs first"
        )
    if "llm" in unique:
        settings = get_settings()
        base = settings.extraction_llm_base_url
        hosted = settings.extraction_llm_provider == "openai_compatible" and not (
            base and base_url_is_local(base)
        )
        if hosted:
            project = db.get(Project, document.project_id)
            if not settings.hosted_llm_enabled or project is None or not project.allow_hosted_llm:
                raise ApiProblem(
                    422,
                    "llm-not-allowed",
                    "Hosted LLM not allowed",
                    "hosted extraction needs QURYLYS_HOSTED_LLM_ENABLED and "
                    "project.allow_hosted_llm",
                )
    return [m for m in ("rule", "llm") if m in unique]


@router.post("/documents/{document_id}/reprocess", status_code=202, response_model=JobOut)
def reprocess(
    document_id: uuid.UUID,
    response: Response,
    db: Db,
    enqueue: Annotated[Enqueuer, Depends(get_enqueuer)],
    body: ReprocessBody | None = None,
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> JobOut:
    document = get_document_or_404(db, document_id)
    methods = _validated_methods((body or ReprocessBody()).methods, db, document)
    return _start(db, enqueue, response, document_id, "reprocess", methods, idempotency_key)


@router.get("/documents/{document_id}/jobs", response_model=list[JobOut])
def list_jobs(
    document_id: uuid.UUID, response: Response, db: Db, limit: Limit = 50, cursor: Cursor = None
) -> list[JobOut]:
    """Newest first. The body stays a plain list; the next page cursor is in `X-Next-Cursor`."""
    get_document_or_404(db, document_id)
    rows, nxt = paginate(
        db,
        select(ProcessingJob).where(ProcessingJob.document_id == document_id),
        ProcessingJob.created_at,
        ProcessingJob.id,
        limit,
        cursor,
    )
    if nxt is not None:
        response.headers["X-Next-Cursor"] = nxt
    return jobs_out(db, rows)


def _review_out(r: FieldReview, value_type: str) -> ReviewOut:
    return ReviewOut(
        id=r.id,
        field_id=r.extracted_field_id,
        seq=r.seq,
        action=r.action,
        corrected_value=review_service.present(value_type, r.corrected_value),
        resulting_value=review_service.present(value_type, r.resulting_value),
        reason_code=r.reason_code,
        comment=r.comment,
        reviewer=r.reviewer,
        created_at=r.created_at,
    )


def _field_out(
    field: ExtractedField,
    reviews: list[FieldReview],
    reviewed_prediction: dict[uuid.UUID, str | None],
    validation_status: str = "unchecked",
) -> FieldOut:
    """`reviews` are the newest reviews of this field's (document, field_name), ordered by seq."""
    latest = reviews[-1] if reviews else None
    current = review_service.effective_value(field, latest)
    candidate: str | None = None
    if (
        latest is not None
        and latest.action != "reject"
        and latest.extracted_field_id != field.id
        and field.normalized_value is not None
        # a new prediction that merely repeats the reviewed prediction is not news
        and field.normalized_value != reviewed_prediction.get(latest.extracted_field_id)
        and field.normalized_value != latest.resulting_value
    ):
        candidate = field.normalized_value
    vt = field.value_type
    return FieldOut(
        id=field.id,
        field_name=field.field_name,
        value_type=vt,
        raw_value=field.raw_value,
        normalized_value=review_service.present(vt, field.normalized_value),
        current_value=review_service.present(vt, current),
        candidate_value=review_service.present(vt, candidate),
        review_seq=latest.seq if latest else 0,
        method=field.method,
        rule_id=field.rule_id,
        uncalibrated_confidence=field.uncalibrated_confidence,
        evidence_status=field.evidence_status,
        flags=list(field.flags or []),
        evidence=[
            EvidenceOut(
                page_no=e.page.page_no,
                bbox=[float(x) for x in e.bbox],
                page_width=float(e.page.width),
                page_height=float(e.page.height),
                text_span=e.text_span,
                source=e.source,
            )
            for e in field.evidence
        ],
        validation_status=cast(Any, validation_status),
        reviews=[_review_out(r, vt) for r in reviews],
        reviews_truncated=latest is not None and latest.seq > len(reviews),
    )


@router.get("/documents/{document_id}/fields", response_model=FieldsOut)
def get_fields(document_id: uuid.UUID, db: Db, run_id: uuid.UUID | None = None) -> FieldsOut:
    """Fields of the current (or requested) run plus the review history per field_name.

    Reviews belong to (document, field_name), so they survive reprocessing; a new prediction
    that differs from a reviewed value is returned as `candidate_value`.
    """
    document = get_document_or_404(db, document_id)
    if run_id is None:
        run_id = db.scalar(
            select(ProcessingJob.current_run_id)
            .where(
                ProcessingJob.document_id == document_id, ProcessingJob.current_run_id.is_not(None)
            )
            .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
            .limit(1)
        )
    elif (
        db.scalar(
            select(ExtractionRun.id).where(
                ExtractionRun.id == run_id, ExtractionRun.document_id == document_id
            )
        )
        is None
    ):
        raise ApiProblem(404, "not-found", "Extraction run not found")
    if run_id is None:
        return FieldsOut(extraction_run_id=None, fields=[])

    fields = list(
        db.scalars(
            select(ExtractedField)
            .where(ExtractedField.extraction_run_id == run_id)
            .options(selectinload(ExtractedField.evidence).selectinload(FieldEvidence.page))
            .order_by(ExtractedField.field_name)
        )
    )
    reviews: dict[str, list[FieldReview]] = {f.field_name: [] for f in fields}
    rank = (
        func.row_number()
        .over(partition_by=FieldReview.field_name, order_by=FieldReview.seq.desc())
        .label("rk")
    )
    newest = (
        select(FieldReview.id, rank)
        .where(FieldReview.document_id == document_id, FieldReview.field_name.in_(reviews))
        .subquery()
    )
    for r in db.scalars(
        select(FieldReview)
        .join(newest, newest.c.id == FieldReview.id)
        .where(newest.c.rk <= REVIEWS_INLINE_CAP)
        .order_by(FieldReview.seq)
    ):
        reviews[r.field_name].append(r)
    reviewed_ids = {r.extracted_field_id for rs in reviews.values() for r in rs}
    reviewed_prediction = {
        fid: value
        for fid, value in db.execute(
            select(ExtractedField.id, ExtractedField.normalized_value).where(
                ExtractedField.id.in_(reviewed_ids)
            )
        )
    }
    statuses = validation_service.field_validation_statuses(
        db,
        document.project_id,
        document_id,
        run_id,
        fields,
        {name: rs[-1].seq for name, rs in reviews.items() if rs},
    )
    return FieldsOut(
        extraction_run_id=run_id,
        fields=[
            _field_out(f, reviews[f.field_name], reviewed_prediction, statuses[f.id])
            for f in fields
        ],
    )


@router.post(
    "/documents/{document_id}/fields/{field_id}/reviews",
    status_code=201,
    response_model=ReviewReceiptOut,
)
def create_review(
    document_id: uuid.UUID, field_id: uuid.UUID, body: ReviewCreate, response: Response, db: Db
) -> ReviewReceiptOut:
    project_id = get_document_or_404(db, document_id).project_id
    field = review_service.get_field_for_document(db, document_id, field_id)
    value_type = field.value_type
    review, created = review_service.add_review(
        db,
        field,
        document_id,
        action=body.action,
        value=body.value,
        reason_code=body.reason_code,
        comment=body.comment,
        reviewer=body.reviewer,
        expected_seq=body.expected_seq,
    )
    # add_review has committed. Detach the successful receipt before validation can
    # roll back/expire ORM objects or lose its DB connection. Never replay the review.
    receipt = ReviewReceiptOut(**_review_out(review, value_type).model_dump())
    if not created:
        response.status_code = 200
    elif body.action == "correct":
        try:
            run = validation_service.run_validation(db, project_id)
            status: Literal["completed", "incomplete", "failed"] = (
                "failed"
                if run.status != "completed"
                else "incomplete"
                if (run.counts or {}).get("incomplete_inputs")
                else "completed"
            )
            receipt.revalidation = ReviewValidationOut(status=status, run_id=run.id)
        except Exception as exc:
            # The correction is durable even if this independent validation fails.
            # A lost commit response may also hide a completed validation: say unconfirmed.
            with suppress(Exception):
                db.rollback()
            receipt.revalidation = ReviewValidationOut(status="unconfirmed")
            log.warning(
                "review.revalidation_unconfirmed",
                project_id=str(project_id),
                review_id=str(receipt.id),
                error_type=type(exc).__name__,
            )
    return receipt


@router.get("/documents/{document_id}/fields/{field_id}/reviews", response_model=Page[ReviewOut])
def list_reviews(
    document_id: uuid.UUID, field_id: uuid.UUID, db: Db, limit: Limit = 50, cursor: Cursor = None
) -> Page[ReviewOut]:
    """Full review history of the field's (document, field_name), newest first, cursor-paged."""
    get_document_or_404(db, document_id)
    field = review_service.get_field_for_document(db, document_id, field_id)
    rows, nxt = paginate(
        db,
        select(FieldReview).where(
            FieldReview.document_id == document_id, FieldReview.field_name == field.field_name
        ),
        FieldReview.created_at,
        FieldReview.id,
        limit,
        cursor,
    )
    return Page(items=[_review_out(r, field.value_type) for r in rows], next_cursor=nxt)
