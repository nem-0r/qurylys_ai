"""Request/response models (snake_case, decimals as strings)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator


class ProjectCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: Annotated[str, StringConstraints(max_length=2000)] | None = None
    allow_hosted_llm: bool = False


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None
    ) = None
    allow_hosted_llm: StrictBool | None = None

    @model_validator(mode="after")
    def required_values(self) -> "ProjectPatch":
        if any(
            name in self.model_fields_set and getattr(self, name) is None
            for name in ("name", "allow_hosted_llm")
        ):
            raise ValueError("name and allow_hosted_llm cannot be null")
        return self


class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    allow_hosted_llm: bool
    document_count: int
    archived_at: datetime | None = None
    created_at: datetime


class LatestJobOut(BaseModel):
    """The document's newest processing job: lets lists show progress without a query per row."""

    id: uuid.UUID
    kind: str
    status: str
    finished_at: datetime | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    filename_original: str
    sha256: str
    size_bytes: int
    doc_type: str
    language: str
    page_count: int | None
    status: str
    index_status: str = "not_indexed"  # vector index: not_indexed | pending | indexed | failed
    latest_job: LatestJobOut | None = None
    created_at: datetime


class JobError(BaseModel):
    category: str | None
    message: str | None


class JobStageOut(BaseModel):
    """Persisted latest-attempt facts; never expose native/model exception text."""

    stage: str
    status: Literal["succeeded", "failed", "skipped"]
    duration_ms: int | None = None
    error_code: Literal["stage_failed"] | None = None


class JobOut(BaseModel):
    id: uuid.UUID
    scope: str = "document"
    document_id: uuid.UUID | None
    kind: str
    status: str
    cancel_requested: bool = False
    attempts: int
    error: JobError | None
    stage_timings: dict[str, Any] | None
    latest_attempt_no: int | None = None
    stages: list[JobStageOut] = Field(default_factory=list)
    created_at: datetime
    finished_at: datetime | None


class ReprocessRequest(BaseModel):
    """Only the deterministic `rule` method exists so far; llm/vlm arrive with later phases."""

    methods: list[Literal["rule"]] = Field(default=["rule"], min_length=1)
    provider: str | None = None


class UploadAccepted(BaseModel):
    document_id: uuid.UUID
    job_id: uuid.UUID
    job: JobOut


class PageOut(BaseModel):
    page_no: int
    width: float
    height: float
    rotation: int
    has_text_layer: bool
    is_probably_scanned: bool


class EvidenceOut(BaseModel):
    page_no: int
    bbox: list[float]
    page_width: float
    page_height: float
    text_span: str | None
    source: str


class ReviewOut(BaseModel):
    id: uuid.UUID
    field_id: uuid.UUID
    seq: int
    action: str
    corrected_value: str | None
    resulting_value: str | None
    reason_code: str | None
    comment: str | None
    reviewer: str
    created_at: datetime


class ReviewValidationOut(BaseModel):
    status: Literal["completed", "incomplete", "failed", "unconfirmed"]
    run_id: uuid.UUID | None = None


class ReviewReceiptOut(ReviewOut):
    """POST receipt only; validation cannot undo the already committed review."""

    revalidation: ReviewValidationOut | None = None


class FieldOut(BaseModel):
    id: uuid.UUID
    field_name: str
    value_type: str
    raw_value: str | None
    normalized_value: str | None
    current_value: str | None
    # New prediction that differs from an earlier reviewed value (after reprocessing).
    candidate_value: str | None = None
    review_seq: int = 0
    method: str
    rule_id: str | None
    uncalibrated_confidence: Decimal | None
    evidence_status: str
    # Extraction review flags, e.g. ocr_low_quality, amount_words_mismatch, match:fuzzy.
    flags: list[str] = []
    evidence: list[EvidenceOut]
    validation_status: Literal["ok", "warning", "error", "unchecked"] = "unchecked"
    # At most the newest REVIEWS_INLINE_CAP reviews; page the rest via
    # GET /documents/{id}/fields/{field_id}/reviews.
    reviews: list[ReviewOut]
    reviews_truncated: bool = False


class FieldsOut(BaseModel):
    extraction_run_id: uuid.UUID | None
    fields: list[FieldOut]


class ReviewCreate(BaseModel):
    action: Literal["approve", "correct", "reject"]
    expected_seq: Annotated[int, Field(ge=0)]
    value: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    reason_code: (
        Literal["ocr_error", "wrong_value", "wrong_field", "formatting", "other"] | None
    ) = None
    comment: Annotated[str, StringConstraints(max_length=2000)] | None = None
    reviewer: Annotated[str, StringConstraints(min_length=1, max_length=120)] = Field(
        default="local"
    )


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None
