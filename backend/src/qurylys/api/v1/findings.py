"""Validation, findings and BoQ-line endpoints (BP-05, BP-06).

Choices
- ``POST /projects/{id}/validate`` runs **synchronously** and returns the finished run (201):
  the rules are pure Decimal code over a few hundred rows, so a job/poll round trip would only
  add failure modes. The response shape (a run resource) lets it become a 202 job later.
- ``GET /projects/{id}/findings`` lists the findings of the latest run (or ``?run_id=``) with
  cursor pagination and ``counts`` grouped by category / severity / status over the whole run
  (not only the current page or filter), so UI facets stay stable while filtering.
- ``PATCH /findings/{id}`` needs ``expected_version`` (optimistic concurrency); 409 on a stale
  version, on a finding of an older run, or on an illegal transition.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.api.v1.documents import get_document_or_404
from qurylys.api.v1.projects import get_project_or_404
from qurylys.db.models import (
    BoqLine,
    ExtractionRun,
    FindingBoqLine,
    FindingField,
    ValidationFinding,
    ValidationRun,
)
from qurylys.db.session import get_db
from qurylys.validation import service
from qurylys.validation.money import dec_str

router = APIRouter(tags=["validation"])
Db = Annotated[Session, Depends(get_db)]


def _d(value: Decimal | None, places: int = 2) -> str | None:
    return None if value is None else dec_str(value, places)


class EvidenceItem(BaseModel):
    document_id: uuid.UUID
    page_no: int
    bbox: list[float]
    label: str | None = None
    text: str | None = None
    page_width: float | None = None
    page_height: float | None = None


class FindingEventOut(BaseModel):
    seq: int
    event_type: str
    from_status: str | None
    to_status: str
    actor: str
    comment: str | None
    created_at: datetime


class FindingOut(BaseModel):
    id: uuid.UUID
    validation_run_id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID | None
    category: str
    severity: str
    rule_id: str
    subject_key: str
    provenance: str
    explanation: str
    expected: str | None
    actual: str | None
    details: dict[str, Any]
    affected_fields: list[str]
    affected_lines: list[int]
    affected_field_ids: list[uuid.UUID]
    affected_boq_line_ids: list[uuid.UUID]
    evidence: list[EvidenceItem]
    status: str
    version: int
    previous_finding_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    events: list[FindingEventOut] | None = None


class FindingCounts(BaseModel):
    total: int
    by_category: dict[str, int]
    by_severity: dict[str, int]
    by_status: dict[str, int]


class RunOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    status: str
    rules_version: str
    counts: dict[str, Any] | None
    error: str | None
    # Machine-readable failure class; `stale_inputs` = data changed during validation, rerun.
    error_code: str | None = None
    created_at: datetime
    finished_at: datetime | None


class FindingsPage(BaseModel):
    items: list[FindingOut]
    next_cursor: str | None
    counts: FindingCounts
    run: RunOut | None


class FindingPatch(BaseModel):
    status: Literal["open", "confirmed", "dismissed"]
    comment: str | None = Field(default=None, max_length=2000)
    expected_version: int = Field(ge=1)
    reviewer: str = Field(default="local", min_length=1, max_length=120)


def _run_out(run: ValidationRun) -> RunOut:
    return RunOut(
        id=run.id,
        project_id=run.project_id,
        status=run.status,
        rules_version=run.rules_version,
        counts=run.counts,
        error=run.error,
        error_code=("stale_inputs" if (run.error or "").startswith("stale_inputs:") else None),
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


def _finding_out(
    f: ValidationFinding,
    field_ids: dict[uuid.UUID, list[uuid.UUID]],
    line_ids: dict[uuid.UUID, list[uuid.UUID]],
    *,
    with_events: bool = False,
) -> FindingOut:
    return FindingOut(
        id=f.id,
        validation_run_id=f.validation_run_id,
        project_id=f.project_id,
        document_id=f.document_id,
        category=f.category,
        severity=f.severity,
        rule_id=f.rule_id,
        subject_key=f.subject_key,
        provenance=f.provenance,
        explanation=f.explanation,
        expected=_d(f.expected),
        actual=_d(f.actual),
        details=f.details,
        affected_fields=list(f.affected_fields),
        affected_lines=list(f.affected_lines),
        affected_field_ids=field_ids.get(f.id, []),
        affected_boq_line_ids=line_ids.get(f.id, []),
        evidence=[EvidenceItem.model_validate(e) for e in f.evidence],
        status=f.status,
        version=f.version,
        previous_finding_id=f.previous_finding_id,
        created_at=f.created_at,
        updated_at=f.updated_at,
        events=(
            [
                FindingEventOut(
                    seq=e.seq,
                    event_type=e.event_type,
                    from_status=e.from_status,
                    to_status=e.to_status,
                    actor=e.actor,
                    comment=e.comment,
                    created_at=e.created_at,
                )
                for e in f.events
            ]
            if with_events
            else None
        ),
    )


def _links(
    db: Session, ids: list[uuid.UUID]
) -> tuple[dict[uuid.UUID, list[uuid.UUID]], dict[uuid.UUID, list[uuid.UUID]]]:
    fields: dict[uuid.UUID, list[uuid.UUID]] = {}
    lines: dict[uuid.UUID, list[uuid.UUID]] = {}
    for fid, xid in db.execute(
        select(FindingField.finding_id, FindingField.extracted_field_id).where(
            FindingField.finding_id.in_(ids)
        )
    ):
        fields.setdefault(fid, []).append(xid)
    for fid, bid in db.execute(
        select(FindingBoqLine.finding_id, FindingBoqLine.boq_line_id).where(
            FindingBoqLine.finding_id.in_(ids)
        )
    ):
        lines.setdefault(fid, []).append(bid)
    return fields, lines


@router.post("/projects/{project_id}/validate", status_code=201, response_model=RunOut)
def validate_project(project_id: uuid.UUID, response: Response, db: Db) -> RunOut:
    get_project_or_404(db, project_id)
    run = service.run_validation(db, project_id)
    response.headers["Location"] = f"/api/v1/projects/{project_id}/findings?run_id={run.id}"
    return _run_out(run)


@router.get("/projects/{project_id}/findings", response_model=FindingsPage)
def list_findings(
    project_id: uuid.UUID,
    db: Db,
    category: str | None = None,
    severity: str | None = None,
    status: str | None = None,
    document_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
) -> FindingsPage:
    get_project_or_404(db, project_id)
    if run_id is None:
        run = service.latest_run(db, project_id)
    else:
        run = db.scalar(
            select(ValidationRun).where(
                ValidationRun.id == run_id, ValidationRun.project_id == project_id
            )
        )
        if run is None:
            raise ApiProblem(404, "not-found", "Validation run not found")
    if run is None:
        return FindingsPage(
            items=[],
            next_cursor=None,
            counts=FindingCounts(total=0, by_category={}, by_severity={}, by_status={}),
            run=None,
        )
    base = select(ValidationFinding).where(ValidationFinding.validation_run_id == run.id)
    stmt = base
    for col, val in (
        (ValidationFinding.category, category),
        (ValidationFinding.severity, severity),
        (ValidationFinding.status, status),
        (ValidationFinding.document_id, document_id),
    ):
        if val is not None:
            stmt = stmt.where(col == val)
    rows, nxt = paginate(
        db, stmt, ValidationFinding.created_at, ValidationFinding.id, limit, cursor
    )
    fields, lines = _links(db, [f.id for f in rows])

    def grouped(col: Any) -> dict[str, int]:
        q = (
            select(col, func.count())
            .where(ValidationFinding.validation_run_id == run.id)
            .group_by(col)
        )
        return {str(k): int(n) for k, n in db.execute(q)}

    by_status = grouped(ValidationFinding.status)
    counts = FindingCounts(
        total=sum(by_status.values()),
        by_category=grouped(ValidationFinding.category),
        by_severity=grouped(ValidationFinding.severity),
        by_status=by_status,
    )
    return FindingsPage(
        items=[_finding_out(f, fields, lines) for f in rows],
        next_cursor=nxt,
        counts=counts,
        run=_run_out(run),
    )


def _get_finding(db: Session, finding_id: uuid.UUID) -> ValidationFinding:
    f = db.get(ValidationFinding, finding_id)
    if f is None:
        raise ApiProblem(404, "not-found", "Finding not found")
    return f


@router.get("/findings/{finding_id}", response_model=FindingOut)
def get_finding(finding_id: uuid.UUID, db: Db) -> FindingOut:
    f = _get_finding(db, finding_id)
    fields, lines = _links(db, [f.id])
    return _finding_out(f, fields, lines, with_events=True)


@router.patch("/findings/{finding_id}", response_model=FindingOut)
def patch_finding(finding_id: uuid.UUID, body: FindingPatch, db: Db) -> FindingOut:
    service.update_finding_status(
        db,
        finding_id,
        status=body.status,
        comment=body.comment,
        expected_version=body.expected_version,
        actor=body.reviewer,
    )
    f = _get_finding(db, finding_id)
    db.refresh(f)
    fields, lines = _links(db, [f.id])
    return _finding_out(f, fields, lines, with_events=True)


# --------------------------------------------------------------------------- BoQ lines


class BoqCellOut(BaseModel):
    text: str
    bbox: list[float] | None
    page_no: int


class BoqLineOut(BaseModel):
    id: uuid.UUID
    row_index: int
    row_kind: str
    page_no: int
    item_code: str | None
    description: str | None
    unit_raw: str | None
    unit_normalized: str | None
    quantity: str | None
    unit_price: str | None
    line_total: str | None
    quantity_raw: str | None
    unit_price_raw: str | None
    line_total_raw: str | None
    section: str | None
    method: str
    table_mode: str
    parse_flags: list[str]
    row_bbox: list[float]
    cells: dict[str, BoqCellOut]
    page_width: float
    page_height: float


class BoqLinesOut(BaseModel):
    extraction_run_id: uuid.UUID | None
    lines: list[BoqLineOut]


@router.get("/documents/{document_id}/boq-lines", response_model=BoqLinesOut)
def get_boq_lines(
    document_id: uuid.UUID, db: Db, run_id: uuid.UUID | None = None, row_kind: str | None = None
) -> BoqLinesOut:
    """BoQ rows of the document's current (or requested) extraction run, in document order.
    Money/quantities are decimal strings; every ``*_raw`` is the text exactly as extracted."""
    get_document_or_404(db, document_id)
    if run_id is None:
        run_id = service.current_run_id(db, document_id)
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
        return BoqLinesOut(extraction_run_id=None, lines=[])
    stmt = select(BoqLine).where(BoqLine.extraction_run_id == run_id)
    if row_kind is not None:
        stmt = stmt.where(BoqLine.row_kind == row_kind)
    out: list[BoqLineOut] = []
    for r in db.scalars(stmt.order_by(BoqLine.row_index)):
        out.append(
            BoqLineOut(
                id=r.id,
                row_index=r.row_index,
                row_kind=r.row_kind,
                page_no=r.page.page_no,
                item_code=r.item_code,
                description=r.description,
                unit_raw=r.unit_raw,
                unit_normalized=r.unit_normalized,
                quantity=_d(r.quantity),
                unit_price=_d(r.unit_price),
                line_total=_d(r.line_total),
                quantity_raw=r.quantity_raw,
                unit_price_raw=r.unit_price_raw,
                line_total_raw=r.line_total_raw,
                section=r.section,
                method=r.method,
                table_mode=r.table_mode,
                parse_flags=list(r.parse_flags),
                row_bbox=[float(x) for x in r.row_bbox],
                cells={k: BoqCellOut.model_validate(v) for k, v in r.cells.items()},
                page_width=float(r.page.width),
                page_height=float(r.page.height),
            )
        )
    return BoqLinesOut(extraction_run_id=run_id, lines=out)
