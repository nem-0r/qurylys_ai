"""Pydantic v2 request/response models of /api/v1/eval (also the OpenAPI contract)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

SchemaName = Literal["contract_v1", "boq_v1"]
ModeName = Literal["blind", "assisted"]
AnnotatorRole = Literal["A", "B"]
FlagName = Literal["value", "not_present", "ambiguous"]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Evidence(BaseModel):
    """Where in the PDF the value is printed: 1-based page, optional bbox [x0, y0, x1, y1] in
    the viewer's displayed page space, optional verbatim text span."""

    page_no: int = Field(ge=1, le=100_000)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    text: str | None = Field(default=None, max_length=2000)

    @field_validator("bbox")
    @classmethod
    def _bbox_ordered(cls, v: list[float] | None) -> list[float] | None:
        if v is not None and not (v[0] < v[2] and v[1] < v[3]):
            raise ValueError("bbox must satisfy x0 < x1 and y0 < y1")
        return v


class TaskCreate(BaseModel):
    name: Name
    project_id: uuid.UUID
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    schema_: SchemaName = Field(alias="schema")
    mode: ModeName = "blind"
    guideline_version: Name = "ag-1"
    boq_sample_pages: int = Field(default=2, ge=1, le=20, description="K sampled pages per BoQ")
    annotators_required: Literal[1, 2] = Field(
        default=2,
        description="1 = the single annotator A resolves units (no agreement); 2 = A and B",
    )
    model_config = ConfigDict(populate_by_name=True)


class Progress(BaseModel):
    docs: int
    labelled_by_A: int = Field(description="documents submitted by annotator A")
    labelled_by_B: int = Field(description="documents submitted by annotator B")
    disputed: int = Field(description="units where A and B disagree and no adjudication exists")
    resolved: int = Field(description="documents fully resolved (both submitted, nothing open)")


class TaskOut(BaseModel):
    id: uuid.UUID
    name: str
    project_id: uuid.UUID
    schema_: SchemaName = Field(alias="schema")
    mode: ModeName
    guideline_version: str
    status: Literal["open", "closed"]
    boq_sample_pages: int
    annotators_required: Literal[1, 2] = 2
    created_at: datetime
    progress: Progress
    model_config = ConfigDict(populate_by_name=True)


class AssignmentCreate(BaseModel):
    document_id: uuid.UUID
    annotator: Name
    role: AnnotatorRole


class AssignmentOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    annotator: str
    role: AnnotatorRole
    submitted: bool = Field(description="this annotator has submitted the document")
    created_at: datetime


class TaskDocumentOut(BaseModel):
    document_id: uuid.UUID
    filename: str
    doc_type: str
    pages: int | None
    language: str = Field(default="unknown", description="Document.language: ru|kk|mixed|unknown")
    sampled_pages: list[int] | None = Field(description="BoQ only: pages to label")
    assignments: list[AssignmentOut]
    status: Literal["unassigned", "in_progress", "disputed", "resolved"]


class TaskDetail(TaskOut):
    documents: list[TaskDocumentOut]


class LabelIn(BaseModel):
    field_name: str = Field(min_length=1, max_length=64)
    line_key: str = Field(default="", max_length=16, description="'' for contract; 'p2:r5' BoQ")
    flag: FlagName
    raw_value: str | None = Field(default=None, max_length=4000, description="as printed")
    evidence: Evidence | None = None
    comment: Comment | None = Field(default=None, description="optional annotator note")


class LabelsSubmit(BaseModel):
    annotator: Name
    role: AnnotatorRole
    labels: list[LabelIn] = Field(max_length=2000)
    submit: bool = Field(default=False, description="false = save draft, true = final submit")


class LabelOut(_Out):
    id: uuid.UUID
    document_id: uuid.UUID
    annotator: str
    role: Literal["A", "B", "adjudicator"]
    field_name: str
    line_key: str
    flag: FlagName
    raw_value: str | None
    canonical_value: str | None
    evidence: Evidence | None
    mode: ModeName
    guideline_version: str
    rationale: str | None
    comment: str | None
    supersedes_id: uuid.UUID | None
    submitted: bool
    created_at: datetime


class LabelsSaved(BaseModel):
    saved: list[LabelOut] = Field(description="rows appended by this request (may be empty)")
    submitted: bool = Field(description="the document is now submitted by this annotator")


class FormField(BaseModel):
    name: str
    value_type: str
    scored: bool


class SystemField(BaseModel):
    field_name: str
    raw_value: str | None
    normalized_value: str | None
    confidence: float | None
    method: str


class SystemBoqLine(BaseModel):
    page_no: int
    row_index: int
    row_kind: str
    item_code: str | None
    description: str | None
    unit: str | None
    quantity: str | None
    unit_price: str | None
    line_total: str | None
    row_bbox: list[float]


class SystemValues(BaseModel):
    """Pre-labelling values. Present ONLY in assisted mode; always absent/null when blind."""

    extraction_run_id: uuid.UUID | None
    fields: list[SystemField]
    boq_lines: list[SystemBoqLine]


class FormOut(BaseModel):
    task_id: uuid.UUID
    document_id: uuid.UUID
    schema_: SchemaName = Field(alias="schema")
    mode: ModeName
    guideline_version: str
    pages: int | None
    sampled_pages: list[int] | None
    fields: list[FormField]
    row_kinds: list[str] | None
    labels: list[LabelOut] = Field(description="this annotator's latest labels (draft or final)")
    submitted: bool
    system: SystemValues | None = Field(default=None, description="assisted mode only")
    model_config = ConfigDict(populate_by_name=True)


class UnitRef(BaseModel):
    document_id: uuid.UUID
    field_name: str
    line_key: str = ""


class DisputeOut(BaseModel):
    unit: UnitRef
    a: LabelOut | None
    b: LabelOut | None


class AdjudicationBasis(BaseModel):
    """Append-only label versions that the adjudicator actually reviewed."""

    a_id: uuid.UUID | None
    b_id: uuid.UUID | None
    adjudication_id: uuid.UUID | None


class AdjudicationCreate(BaseModel):
    expected_basis: AdjudicationBasis
    annotator: Name
    unit: UnitRef
    flag: FlagName
    raw_value: str | None = Field(default=None, max_length=4000)
    rationale: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    evidence: Evidence | None = None
    comment: Comment | None = None


class FieldAgreementOut(BaseModel):
    field_name: str
    n: int = Field(description="units labelled and submitted by both A and B")
    agreed: int
    percent: float | None
    kappa: float | None = Field(description="categorical fields only; null when undefined")


class AgreementOut(BaseModel):
    applicable: bool = True
    reason: str | None = Field(default=None, description="'single_annotator' when not applicable")
    docs_with_both: int | None = None
    fields: list[FieldAgreementOut] = Field(default_factory=list)


class ScoreRequest(BaseModel):
    method_filter: str | None = Field(
        default=None,
        max_length=64,
        description="only documents whose extraction run used exactly these methods, e.g. 'rule'",
    )


class FieldMetrics(BaseModel):
    n: int
    tp: int
    fp: int
    fp_wrong: int
    fp_spurious: int
    fn: int
    tn: int
    precision: float | None
    recall: float | None
    f1: float | None
    accuracy: float | None
    ci95: dict[str, list[float] | None]
    excluded_ambiguous: int
    disputed: int
    pending: int


class LineMetrics(BaseModel):
    gold_lines: int
    matched: int
    matched_by_item_code: int
    matched_by_order: int
    unmatched_gold: int
    spurious_predicted: int
    line_recall: float | None
    line_recall_ci95: list[float] | None
    line_recall_by_item_code: float | None


class GroupMetrics(BaseModel):
    docs: int
    fields: dict[str, FieldMetrics]
    lines: LineMetrics | None = None


class EvidenceLanguageInfo(BaseModel):
    rule: dict[str, Any] = Field(description="classification rule, thresholds and version")
    units: dict[str, int] = Field(description="units per bucket (ru|kk|und), all unit kinds")
    unavailable_documents: int = Field(description="documents whose page text could not be read")


class ScoreResult(BaseModel):
    schema_: SchemaName = Field(alias="schema")
    mode: ModeName
    assisted_biased: bool = Field(description="labels were pre-filled by the system")
    gold_complete: bool
    single_annotator: bool = Field(
        default=False, description="one annotator: no inter-annotator agreement was measured"
    )
    docs_total: int
    docs_scored: int
    docs_without_extraction: int
    docs_filtered_out: int
    groups: dict[str, GroupMetrics] = Field(description="keyed by extraction methods, e.g. 'rule'")
    warnings: list[str]
    by_document_language: dict[str, dict[str, GroupMetrics]] = Field(
        default_factory=dict,
        description="method group -> Document.language (ru|kk|mixed|und) -> metrics",
    )
    by_evidence_language: dict[str, dict[str, GroupMetrics]] = Field(
        default_factory=dict,
        description="method group -> evidence page language (ru|kk|und) -> field metrics "
        "(no line metrics)",
    )
    evidence_language: EvidenceLanguageInfo | None = None
    model_config = ConfigDict(populate_by_name=True)


class ScoreRunOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    mode: ModeName
    method_filter: str | None
    run_ids: dict[str, Any]
    normalization_version: str
    normalization_sha256: str
    matching_version: str
    gold_complete: bool
    result: ScoreResult
    created_at: datetime
