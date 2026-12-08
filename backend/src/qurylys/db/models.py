"""W1 tables (see docs/DATA_MODEL.md). Enums are text + CHECK; PKs are app-generated UUIDv7."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from qurylys.db.ids import new_id
from qurylys.db.session import Base

DOC_TYPES = ("contract", "boq", "other", "unknown")
LANGUAGES = ("ru", "kk", "mixed", "unknown")
DOC_STATUSES = ("UPLOADED", "PROCESSED", "PROCESSING_FAILED")
INDEX_STATUSES = ("not_indexed", "pending", "indexed", "failed")


class TaskDispatchLease(Base):
    """Ephemeral fencing state for reconciler publication, never business/audit data."""

    __tablename__ = "task_dispatch_lease"
    __table_args__ = (CheckConstraint("kind IN ('index', 'research')", name="kind"),)

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    token: Mapped[uuid.UUID] = mapped_column(Uuid)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Successful claims while this row lived; the research reconciler caps it per run.
    publish_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class VisionInvocationClaim(Base):
    """Permanent pre-HTTP admission; never expire/reclaim after an uncertain call."""

    __tablename__ = "vision_invocation_claim"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("project.id"))
    binding_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VisionArtifactReference(Base):
    """Append-only trusted invocation evidence; never an accepted extraction."""

    __tablename__ = "vision_artifact_reference"
    __table_args__ = (CheckConstraint("size_bytes > 0 AND size_bytes <= 16777216", name="size"),)

    attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("vision_invocation_claim.id"),
        ForeignKey("llm_call_ledger.id"),
        primary_key=True,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("project.id"))
    # Invocation snapshots can be retained even when no product generation was published.
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    generation_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    original_sha256: Mapped[str] = mapped_column(String(64))
    binding_sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VisionCandidateAcceptance(Base):
    """Historical guarded admission, NOT a product generation or human approval."""

    __tablename__ = "vision_candidate_acceptance"

    attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vision_artifact_reference.attempt_id"), primary_key=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("project.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("document.id"))
    generation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("extraction_run.id"))
    original_sha256: Mapped[str] = mapped_column(String(64))
    binding_sha256: Mapped[str] = mapped_column(String(64))
    validation_version: Mapped[str] = mapped_column(Text)
    # Names only: exact values, raw output and evidence stay in the immutable artifact.
    field_names: Mapped[list[str]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


JOB_STATUSES = (
    "PENDING",
    "QUEUED",
    "PROCESSING",
    "COMPLETED",
    "PARTIALLY_COMPLETED",
    "FAILED",
    "CANCELLED",
    "RETRYING",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=new_id)


class Project(Base):
    __tablename__ = "project"
    __table_args__ = (Index("ix_project_created_at", "created_at"),)

    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    allow_hosted_llm: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Document(Base):
    __tablename__ = "document"
    __table_args__ = (
        UniqueConstraint("project_id", "sha256", name="uq_document_project_id_sha256"),
        CheckConstraint(_in("doc_type", DOC_TYPES), name="doc_type"),
        CheckConstraint(_in("language", LANGUAGES), name="language"),
        CheckConstraint(_in("status", DOC_STATUSES), name="status"),
        CheckConstraint(_in("index_status", INDEX_STATUSES), name="index_status"),
        # keyset list: WHERE project_id = ? ORDER BY created_at DESC, id DESC
        Index(
            "ix_document_project_id_created_at_id",
            "project_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    filename_original: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mime_type: Mapped[str] = mapped_column(Text, default="application/pdf")
    doc_type: Mapped[str] = mapped_column(Text, default="unknown", server_default="unknown")
    doc_type_method: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text, default="unknown", server_default="unknown")
    page_count: Mapped[int | None] = mapped_column(Integer)  # real page count of the file
    processed_page_count: Mapped[int | None] = mapped_column(Integer)  # pages actually processed
    status: Mapped[str] = mapped_column(Text, default="UPLOADED", server_default="UPLOADED")
    # Vector-index state (retrieval/indexing.py): the project_docs points of this document.
    index_status: Mapped[str] = mapped_column(
        Text, default="not_indexed", server_default="not_indexed"
    )
    index_version: Mapped[str | None] = mapped_column(Text)
    indexed_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # extraction_run indexed
    indexed_chunk_count: Mapped[int | None] = mapped_column(Integer)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    index_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DocumentPage(Base):
    __tablename__ = "document_page"
    __table_args__ = (
        UniqueConstraint("document_id", "page_no", name="uq_document_page_document_id_page_no"),
        CheckConstraint("rotation IN (0, 90, 180, 270)", name="rotation"),
    )

    id: Mapped[uuid.UUID] = _pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document.id", ondelete="CASCADE"))
    page_no: Mapped[int] = mapped_column(Integer)
    width: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    height: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    rotation: Mapped[int] = mapped_column(SmallInteger, default=0)
    has_text_layer: Mapped[bool] = mapped_column(Boolean)
    text_char_count: Mapped[int] = mapped_column(Integer, default=0)
    is_probably_scanned: Mapped[bool] = mapped_column(Boolean, default=False)


class ProcessingJob(Base):
    __tablename__ = "processing_job"
    __table_args__ = (
        CheckConstraint(_in("status", JOB_STATUSES), name="status"),
        CheckConstraint(_in("kind", ("process", "reprocess", "index")), name="kind"),
        CheckConstraint(_in("scope", ("document", "project", "experiment_run")), name="scope"),
        CheckConstraint("scope <> 'document' OR document_id IS NOT NULL", name="document_scope"),
        CheckConstraint(
            "methods <@ ARRAY['rule', 'llm']::text[] AND cardinality(methods) >= 1",
            name="methods",
        ),
        Index(
            "ix_processing_job_active_status",
            "status",
            postgresql_where=text("status IN ('QUEUED', 'PROCESSING', 'RETRYING')"),
        ),
        # job list / latest job of a document: ORDER BY created_at DESC, id DESC
        Index(
            "ix_processing_job_document_id_created_at_id",
            "document_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        # At most one active job per document; makes /process and /reprocess race-free.
        Index(
            "uq_processing_job_active_document",
            "document_id",
            unique=True,
            postgresql_where=text("status IN ('PENDING', 'QUEUED', 'PROCESSING', 'RETRYING')"),
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    scope: Mapped[str] = mapped_column(Text, default="document", server_default="document")
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(Text, default="process", server_default="process")
    status: Mapped[str] = mapped_column(Text, default="PENDING", server_default="PENDING")
    # use_alter: extraction_run -> job_attempt -> processing_job is a cycle.
    current_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("extraction_run.id", use_alter=True, name="fk_processing_job_current_run_id"),
    )
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Extraction methods requested for this job; the worker reads them from here.
    methods: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=lambda: ["rule"], server_default=text("ARRAY['rule']::text[]")
    )
    error_category: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobAttempt(Base):
    __tablename__ = "job_attempt"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_no", name="uq_job_attempt_job_id_attempt_no"),
        CheckConstraint(
            _in("status", ("running", "succeeded", "partial", "failed")), name="status"
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("processing_job.id", ondelete="CASCADE"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    worker_id: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="running")
    stage_timings: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime] = _ts()
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


STAGE_NAMES = (
    "inspect",
    "detect_language",
    "text",
    "ocr",
    "tables",
    "extract",
    "llm",
    "validate",
    "evidence",
    "persist",
)


class JobStage(Base):
    __tablename__ = "job_stage"
    __table_args__ = (
        UniqueConstraint(
            "job_id", "attempt_no", "stage", name="uq_job_stage_job_id_attempt_no_stage"
        ),
        CheckConstraint(_in("stage", STAGE_NAMES), name="stage"),
        CheckConstraint(_in("status", ("succeeded", "failed", "skipped")), name="status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("processing_job.id", ondelete="CASCADE"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_detail: Mapped[str | None] = mapped_column(Text)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_record"
    __table_args__ = (
        UniqueConstraint("scope", "key", name="uq_idempotency_record_scope_key"),
        Index("ix_idempotency_record_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = _pk()
    key: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[str] = mapped_column(String(64))
    response_status: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _ts()


class ExtractionRun(Base):
    __tablename__ = "extraction_run"
    __table_args__ = (
        # Duplicate delivery of a job can never produce a second run for the same attempt.
        UniqueConstraint("job_attempt_id", name="uq_extraction_run_job_attempt_id"),
        CheckConstraint(_in("status", ("completed", "partial", "failed")), name="status"),
        Index("ix_extraction_run_document_id_created_at", "document_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = _pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document.id", ondelete="CASCADE"))
    job_attempt_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job_attempt.id"))
    pipeline_version: Mapped[str] = mapped_column(Text)
    methods: Mapped[list[str]] = mapped_column(ARRAY(Text))
    provider: Mapped[str | None] = mapped_column(Text)
    model_id: Mapped[str | None] = mapped_column(Text)
    model_version: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    raw_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class ExtractedField(Base):
    __tablename__ = "extracted_field"
    __table_args__ = (
        UniqueConstraint(
            "extraction_run_id",
            "field_name",
            name="uq_extracted_field_extraction_run_id_field_name",
        ),
        CheckConstraint(
            _in("value_type", ("string", "date", "decimal", "party", "currency", "deadline")),
            name="value_type",
        ),
        CheckConstraint(_in("method", ("rule", "ocr", "llm", "vlm")), name="method"),
        CheckConstraint(
            _in("evidence_status", ("located", "unlocated", "not_applicable")),
            name="evidence_status",
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    extraction_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extraction_run.id", ondelete="CASCADE")
    )
    field_name: Mapped[str] = mapped_column(Text)
    value_type: Mapped[str] = mapped_column(Text)
    raw_value: Mapped[str | None] = mapped_column(Text)
    normalized_value: Mapped[str | None] = mapped_column(Text)
    normalized_decimal: Mapped[Decimal | None] = mapped_column(Numeric(20, 4))
    normalized_date: Mapped[date | None] = mapped_column(Date)
    method: Mapped[str] = mapped_column(Text)
    rule_id: Mapped[str | None] = mapped_column(Text)
    uncalibrated_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    evidence_status: Mapped[str] = mapped_column(Text, default="unlocated")
    # Review flags from extraction (ocr_low_quality, amount_words_mismatch, needs_review,
    # match:folded / match:fuzzy ...). Written once with the row, like other prediction columns.
    flags: Mapped[list[str] | None] = mapped_column(
        ARRAY(Text), nullable=True, default=list, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = _ts()

    evidence: Mapped[list["FieldEvidence"]] = relationship(
        viewonly=True, order_by="FieldEvidence.id"
    )


class FieldEvidence(Base):
    __tablename__ = "field_evidence"
    __table_args__ = (
        # boq_line_id arrives with boq_line (W2/W3); until then evidence belongs to a field.
        CheckConstraint(_in("source", ("text_layer", "ocr", "vlm")), name="source"),
        Index("ix_field_evidence_extracted_field_id", "extracted_field_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    extracted_field_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extracted_field.id", ondelete="CASCADE")
    )
    document_page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_page.id"))
    bbox: Mapped[list[Decimal]] = mapped_column(ARRAY(Numeric(10, 2)))
    text_span: Mapped[str | None] = mapped_column(Text)
    char_start: Mapped[int | None] = mapped_column(Integer)
    char_end: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text, default="text_layer")

    page: Mapped[DocumentPage] = relationship(viewonly=True)


REVIEW_REASONS = ("ocr_error", "wrong_value", "wrong_field", "formatting", "other")


class FieldReview(Base):
    """Append-only. Identity is (document_id, field_name) so reviews survive reprocessing;
    extracted_field_id records which run's prediction the reviewer looked at."""

    __tablename__ = "field_review"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "field_name", "seq", name="uq_field_review_document_id_field_name_seq"
        ),
        CheckConstraint(_in("action", ("approve", "correct", "reject")), name="action"),
        CheckConstraint(
            "reason_code IS NULL OR " + _in("reason_code", REVIEW_REASONS), name="reason_code"
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(Text)
    seq: Mapped[int] = mapped_column(Integer)
    extracted_field_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extracted_field.id", ondelete="CASCADE")
    )
    action: Mapped[str] = mapped_column(Text)
    corrected_value: Mapped[str | None] = mapped_column(Text)
    # Effective value after this review: prediction (approve), corrected (correct), NULL (reject).
    resulting_value: Mapped[str | None] = mapped_column(Text)
    reason_code: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(Text, default="local")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


BOQ_ROW_KINDS = ("item", "section", "subtotal", "total", "vat", "total_with_vat")


class BoqLine(Base):
    """One structured BoQ row (docs/DATA_MODEL.md boq_line). Raw strings and parsed Decimals are
    stored side by side; ``cells`` keeps the bbox of every source cell (JSONB: role -> {text,
    bbox, page_no}); ``row_bbox`` is the displayed-space [x0, y0, x1, y1] of the whole row."""

    __tablename__ = "boq_line"
    __table_args__ = (
        UniqueConstraint(
            "extraction_run_id", "row_index", name="uq_boq_line_extraction_run_id_row_index"
        ),
        CheckConstraint(_in("row_kind", BOQ_ROW_KINDS), name="row_kind"),
        CheckConstraint(_in("method", ("rule", "ocr", "llm", "vlm")), name="method"),
        CheckConstraint(_in("table_mode", ("ruled", "borderless")), name="table_mode"),
    )

    id: Mapped[uuid.UUID] = _pk()
    extraction_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extraction_run.id", ondelete="CASCADE")
    )
    document_page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_page.id"))
    row_index: Mapped[int] = mapped_column(Integer)
    row_kind: Mapped[str] = mapped_column(Text, default="item", server_default="item")
    item_code: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    unit_raw: Mapped[str | None] = mapped_column(Text)
    unit_normalized: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    line_total: Mapped[Decimal | None] = mapped_column(Numeric(20, 4))
    quantity_raw: Mapped[str | None] = mapped_column(Text)
    unit_price_raw: Mapped[str | None] = mapped_column(Text)
    line_total_raw: Mapped[str | None] = mapped_column(Text)
    section: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text, default="rule", server_default="rule")
    table_mode: Mapped[str] = mapped_column(Text)
    parse_flags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    row_bbox: Mapped[list[Decimal]] = mapped_column(ARRAY(Numeric(10, 2)))
    cells: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _ts()

    page: Mapped[DocumentPage] = relationship(viewonly=True)


FINDING_CATEGORIES = (
    "missing",
    "arithmetic_mismatch",
    "unsupported_value",
    "document_inconsistency",
    "requires_review",
    "rule_error",
)
FINDING_SEVERITIES = ("info", "warning", "error")
FINDING_STATUSES = ("open", "confirmed", "dismissed", "resolved_by_correction")
FINDING_EVENT_TYPES = ("created", "status_changed", "carried_over", "auto_resolved", "comment")


class ValidationRun(Base):
    __tablename__ = "validation_run"
    __table_args__ = (
        CheckConstraint(_in("status", ("running", "completed", "failed")), name="status"),
        Index("ix_validation_run_project_id_created_at", "project_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = _pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(Text, default="running")
    rules_version: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    inputs_hash: Mapped[str | None] = mapped_column(String(64))
    counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ValidationFinding(Base):
    """A deterministic finding. One row per (validation_run, subject_key); status and version
    are the only mutable columns, every status change is appended to ``finding_event``."""

    __tablename__ = "validation_finding"
    __table_args__ = (
        UniqueConstraint(
            "validation_run_id",
            "subject_key",
            name="uq_validation_finding_validation_run_id_subject_key",
        ),
        CheckConstraint(_in("category", FINDING_CATEGORIES), name="category"),
        CheckConstraint(_in("severity", FINDING_SEVERITIES), name="severity"),
        CheckConstraint(_in("status", FINDING_STATUSES), name="status"),
        CheckConstraint(_in("provenance", ("rule", "model")), name="provenance"),
        Index("ix_validation_finding_project_id_created_at", "project_id", "created_at"),
        Index("ix_validation_finding_validation_run_id_status", "validation_run_id", "status"),
        # findings page: WHERE validation_run_id = ? ORDER BY created_at DESC, id DESC
        Index(
            "ix_validation_finding_run_created_at_id",
            "validation_run_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    validation_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("validation_run.id", ondelete="CASCADE")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document.id", ondelete="SET NULL")
    )
    category: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    rule_id: Mapped[str] = mapped_column(Text)
    subject_key: Mapped[str] = mapped_column(Text)
    provenance: Mapped[str] = mapped_column(Text, default="rule", server_default="rule")
    explanation: Mapped[str] = mapped_column(Text)
    expected: Mapped[Decimal | None] = mapped_column(Numeric(24, 6))
    actual: Mapped[Decimal | None] = mapped_column(Numeric(24, 6))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    affected_fields: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    affected_lines: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), default=list, server_default=text("'{}'")
    )
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    previous_finding_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("validation_finding.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    events: Mapped[list["FindingEvent"]] = relationship(viewonly=True, order_by="FindingEvent.seq")


class FindingEvent(Base):
    """Append-only history of a finding (a DB trigger rejects UPDATE)."""

    __tablename__ = "finding_event"
    __table_args__ = (
        UniqueConstraint("finding_id", "seq", name="uq_finding_event_finding_id_seq"),
        CheckConstraint(_in("event_type", FINDING_EVENT_TYPES), name="event_type"),
        CheckConstraint(
            "from_status IS NULL OR " + _in("from_status", FINDING_STATUSES), name="from_status"
        ),
        CheckConstraint(_in("to_status", FINDING_STATUSES), name="to_status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    finding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("validation_finding.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(Text)
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text, default="system")
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class FindingField(Base):
    """finding -> extracted_field link (fields affected by the finding)."""

    __tablename__ = "validation_finding_field"

    finding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("validation_finding.id", ondelete="CASCADE"), primary_key=True
    )
    extracted_field_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extracted_field.id", ondelete="CASCADE"), primary_key=True
    )


class FindingBoqLine(Base):
    """finding -> boq_line link (lines affected by the finding)."""

    __tablename__ = "validation_finding_boq_line"

    finding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("validation_finding.id", ondelete="CASCADE"), primary_key=True
    )
    boq_line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("boq_line.id", ondelete="CASCADE"), primary_key=True
    )


from qurylys.db import audit_models, chat_models, package_models, research_models  # noqa: E402, F401  (register tables)
