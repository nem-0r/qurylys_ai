"""Database side of validation: load inputs, run the pure rules, persist findings.

Design
- A run is synchronous (MVP): the rules are pure Decimal code over a few hundred rows.
- A project-level advisory lock serializes runs, so carry-over below is race-free.
- Findings are rows of a run, unique by ``(validation_run_id, subject_key)``. On a new run a
  finding whose previous finding (same ``subject_key``) has the same ``fingerprint`` (identical
  operands) inherits that finding's status (dismissed stays dismissed, AC-05.7); if the operands
  changed it starts ``open``. An open/confirmed finding that is no longer produced is moved to
  ``resolved_by_correction`` with an ``auto_resolved`` event. Nothing is ever deleted.
- Every status change is an appended ``finding_event`` row; ``version`` implements optimistic
  concurrency for ``PATCH``.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, cast

from sqlalchemy import CursorResult, func, select, text, update
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.db.ids import new_id
from qurylys.db.models import (
    BoqLine,
    Document,
    ExtractedField,
    FieldEvidence,
    FindingBoqLine,
    FindingEvent,
    FindingField,
    ProcessingJob,
    ValidationFinding,
    ValidationRun,
)
from qurylys.documents import review as review_service
from qurylys.validation.config import RULES_VERSION, ValidationConfig
from qurylys.validation.model import BoqDoc, ContractDoc, EvalResult, LineIn
from qurylys.validation.rules import evaluate

OPEN = "open"
USER_STATUSES = frozenset({"open", "confirmed", "dismissed"})
# status -> statuses a reviewer may move it to (resolved_by_correction is system-only)
USER_TRANSITIONS: dict[str, frozenset[str]] = {
    "open": frozenset({"confirmed", "dismissed"}),
    "confirmed": frozenset({"open", "dismissed"}),
    "dismissed": frozenset({"open", "confirmed"}),
    "resolved_by_correction": frozenset({"open"}),
}
_GROUP_OF_RULE = {
    "boq": "boq",
    "contract": "contract",
    "llm": "contract",
    "compare": "compare",
    "rule_error": "",
}


# --------------------------------------------------------------------------- loading


def current_run_id(session: Session, document_id: uuid.UUID) -> uuid.UUID | None:
    return session.scalar(
        select(ProcessingJob.current_run_id)
        .where(ProcessingJob.document_id == document_id, ProcessingJob.current_run_id.is_not(None))
        .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
        .limit(1)
    )


def _decimal(v: str | None) -> Decimal | None:
    if v is None:
        return None
    try:
        d = Decimal(v)
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _load_contract(session: Session, doc: Document, *, supplementary: bool = False) -> ContractDoc:
    run_id = current_run_id(session, doc.id)
    if run_id is None:
        return ContractDoc(doc.id, doc.filename_original)
    fields = list(
        session.scalars(select(ExtractedField).where(ExtractedField.extraction_run_id == run_id))
    )
    values: dict[str, str | None] = {}
    ids: dict[str, uuid.UUID] = {}
    evidence: dict[str, list[dict[str, Any]]] = {}
    unlocated: list[tuple[str, str | None]] = []
    for f in fields:
        ids[f.field_name] = f.id
        latest = review_service.latest_review(session, doc.id, f.field_name)
        values[f.field_name] = review_service.effective_value(f, latest)
        # Any human decision on the field (approve / correct / reject) settles the question.
        if f.method == "llm" and f.evidence_status == "unlocated" and latest is None:
            unlocated.append((f.field_name, f.normalized_value))
        evidence[f.field_name] = [
            {
                "document_id": str(doc.id),
                "page_no": e.page.page_no,
                "bbox": [float(x) for x in e.bbox],
                "label": f.field_name,
                "text": e.text_span,
                "page_width": float(e.page.width),
                "page_height": float(e.page.height),
            }
            for e in session.scalars(
                select(FieldEvidence)
                .where(FieldEvidence.extracted_field_id == f.id)
                .order_by(FieldEvidence.id)
            )
        ]
    contract_date: date | None = None
    if values.get("contract_date"):
        try:
            contract_date = date.fromisoformat(str(values["contract_date"]))
        except ValueError:
            contract_date = None
    deadline: dict[str, Any] | None = None
    if values.get("completion_deadline"):
        try:
            parsed = json.loads(str(values["completion_deadline"]))
            deadline = parsed if isinstance(parsed, dict) else None
        except ValueError:
            deadline = None
    return ContractDoc(
        document_id=doc.id,
        name=doc.filename_original,
        contract_number=values.get("contract_number"),
        contract_date=contract_date,
        total_amount=_decimal(values.get("total_amount")),
        currency=values.get("currency"),
        deadline=deadline,
        field_ids=ids,
        evidence=evidence,
        llm_unlocated=tuple(sorted(unlocated)),
        supplementary=supplementary,
    )


def _load_boq(session: Session, doc: Document) -> BoqDoc:
    run_id = current_run_id(session, doc.id)
    if run_id is None:
        return BoqDoc(doc.id, doc.filename_original, ())
    rows = list(
        session.scalars(
            select(BoqLine).where(BoqLine.extraction_run_id == run_id).order_by(BoqLine.row_index)
        )
    )
    dims: dict[int, tuple[float, float]] = {}
    lines: list[LineIn] = []
    for r in rows:
        dims[r.page.page_no] = (float(r.page.width), float(r.page.height))
        bb = r.row_bbox
        lines.append(
            LineIn(
                row_index=r.row_index,
                row_kind=r.row_kind,
                page_no=r.page.page_no,
                item_code=r.item_code,
                description=r.description,
                unit_raw=r.unit_raw,
                unit_normalized=r.unit_normalized,
                quantity=r.quantity,
                unit_price=r.unit_price,
                line_total=r.line_total,
                quantity_raw=r.quantity_raw,
                unit_price_raw=r.unit_price_raw,
                line_total_raw=r.line_total_raw,
                section=r.section,
                flags=tuple(r.parse_flags),
                row_bbox=(float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])),
                cells=dict(r.cells),
                boq_line_id=r.id,
            )
        )
    return BoqDoc(doc.id, doc.filename_original, tuple(lines), dims)


def load_inputs(session: Session, project_id: uuid.UUID) -> tuple[list[BoqDoc], list[ContractDoc]]:
    docs = list(
        session.scalars(
            select(Document)
            .where(Document.project_id == project_id)
            .order_by(Document.created_at, Document.id)
        )
    )
    boqs = [_load_boq(session, d) for d in docs if d.doc_type == "boq"]
    contracts = [_load_contract(session, d) for d in docs if d.doc_type == "contract"]
    # Documents uploaded without a type ("unknown") may still carry model-extracted fields whose
    # source was not found: those need the review warning too, but nothing else.
    for d in docs:
        if d.doc_type in ("boq", "contract"):
            continue
        extra = _load_contract(session, d, supplementary=True)
        if extra.llm_unlocated:
            contracts.append(extra)
    return boqs, contracts


# --------------------------------------------------------------------------- events


def _next_seq(session: Session, finding_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.coalesce(func.max(FindingEvent.seq), 0)).where(
                FindingEvent.finding_id == finding_id
            )
        )
        or 0
    ) + 1


def add_event(
    session: Session,
    finding_id: uuid.UUID,
    seq: int,
    event_type: str,
    from_status: str | None,
    to_status: str,
    actor: str,
    comment: str | None,
) -> None:
    session.add(
        FindingEvent(
            id=new_id(),
            finding_id=finding_id,
            seq=seq,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            comment=comment,
        )
    )


# --------------------------------------------------------------------------- run


def _lock_project(session: Session, project_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"validation:{project_id}"},
    )


def _group_of(rule_id: str) -> str:
    return _GROUP_OF_RULE.get(rule_id.split(".", 1)[0], "")


def _persist(
    session: Session, run: ValidationRun, prev_run_id: uuid.UUID | None, result: EvalResult
) -> list[ValidationFinding]:
    prev: dict[str, ValidationFinding] = {}
    if prev_run_id is not None:
        prev = {
            f.subject_key: f
            for f in session.scalars(
                select(ValidationFinding).where(ValidationFinding.validation_run_id == prev_run_id)
            )
        }
    created: list[ValidationFinding] = []
    seen: set[str] = set()
    for d in result.drafts:
        if d.subject_key in seen:  # defensive: subject_key is unique per run by construction
            continue
        seen.add(d.subject_key)
        fp = d.fingerprint()
        old = prev.get(d.subject_key)
        status, note = OPEN, None
        if old is not None:
            if old.fingerprint == fp and old.status != "resolved_by_correction":
                status = old.status
            elif old.status in ("confirmed", "dismissed"):
                note = (
                    f"значения изменились; статус «{old.status}» предыдущего результата "
                    "не перенесён"
                )
            elif old.status == "resolved_by_correction":
                note = "условие выявлено повторно после автоматического закрытия"
        f = ValidationFinding(
            id=new_id(),
            validation_run_id=run.id,
            project_id=run.project_id,
            document_id=d.document_id,
            category=d.category,
            severity=d.severity,
            rule_id=d.rule_id,
            subject_key=d.subject_key,
            explanation=d.explanation,
            expected=d.expected,
            actual=d.actual,
            details=json.loads(json.dumps(d.details, default=str)),
            affected_fields=list(d.affected_fields),
            affected_lines=list(d.affected_lines),
            evidence=list(d.evidence),
            fingerprint=fp,
            status=status,
            version=1,
            previous_finding_id=old.id if old else None,
        )
        session.add(f)
        session.flush()
        add_event(session, f.id, 1, "created", None, OPEN, "system", note)
        if status != OPEN:
            add_event(
                session, f.id, 2, "carried_over", OPEN, status, "system",
                f"перенесено из предыдущей проверки (finding {old.id if old else ''})",
            )  # fmt: skip
        for lid in dict.fromkeys(d.line_ids):
            session.add(FindingBoqLine(finding_id=f.id, boq_line_id=lid))
        for fid in dict.fromkeys(d.field_ids):
            session.add(FindingField(finding_id=f.id, extracted_field_id=fid))
        created.append(f)

    # Findings that are no longer produced are closed by the system, never deleted.
    failed = set(result.failed_groups)
    for key, old in prev.items():
        if key in seen or old.status not in ("open", "confirmed"):
            continue
        if _group_of(old.rule_id) in failed:
            continue  # that group did not run to completion: no conclusion about it
        add_event(
            session, old.id, _next_seq(session, old.id), "auto_resolved", old.status,
            "resolved_by_correction", "system",
            "условие не выявляется при повторной проверке (данные исправлены)",
        )  # fmt: skip
        session.execute(
            update(ValidationFinding)
            .where(ValidationFinding.id == old.id)
            .values(status="resolved_by_correction", version=ValidationFinding.version + 1)
        )
    session.flush()
    return created


def count_findings(findings: list[ValidationFinding]) -> dict[str, Any]:
    return {
        "total": len(findings),
        "by_category": dict(Counter(f.category for f in findings)),
        "by_severity": dict(Counter(f.severity for f in findings)),
        "by_status": dict(Counter(f.status for f in findings)),
    }


def run_validation(
    session: Session, project_id: uuid.UUID, config: ValidationConfig | None = None
) -> ValidationRun:
    """Validate the project (BoQ checks + contract/BoQ comparison). Commits."""
    cfg = config or ValidationConfig()
    _lock_project(session, project_id)
    prev_run_id = session.scalar(
        select(ValidationRun.id)
        .where(ValidationRun.project_id == project_id)
        .order_by(ValidationRun.created_at.desc(), ValidationRun.id.desc())
        .limit(1)
    )
    run = ValidationRun(
        id=new_id(),
        project_id=project_id,
        status="running",
        rules_version=RULES_VERSION,
        config=cfg.as_json(),
        created_at=datetime.now(UTC),
    )
    session.add(run)
    session.flush()
    try:
        boqs, contracts = load_inputs(session, project_id)
        result = evaluate(boqs, contracts, cfg)
        findings = _persist(session, run, prev_run_id, result)
    except Exception as exc:  # recorded as FAILED, never a silent pass (BP-05 F3)
        session.rollback()
        _lock_project(session, project_id)
        run = ValidationRun(
            id=run.id,
            project_id=project_id,
            status="failed",
            rules_version=RULES_VERSION,
            config=cfg.as_json(),
            error=f"{type(exc).__name__}: {exc}"[:1000],
            created_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
        )
        session.add(run)
        session.commit()
        return run
    run.inputs_hash = result.inputs_hash
    run.counts = {**count_findings(findings), "failed_groups": result.failed_groups}
    run.status = "failed" if result.failed_groups else "completed"
    if result.failed_groups:
        run.error = "rule groups failed: " + ", ".join(result.failed_groups)
    run.finished_at = datetime.now(UTC)
    session.commit()
    return run


# --------------------------------------------------------------------------- queries / PATCH


def latest_run(session: Session, project_id: uuid.UUID) -> ValidationRun | None:
    return session.scalar(
        select(ValidationRun)
        .where(ValidationRun.project_id == project_id)
        .order_by(ValidationRun.created_at.desc(), ValidationRun.id.desc())
        .limit(1)
    )


def update_finding_status(
    session: Session,
    finding_id: uuid.UUID,
    *,
    status: str,
    comment: str | None,
    expected_version: int,
    actor: str,
) -> ValidationFinding:
    """Reviewer status change with optimistic concurrency. 404 unknown, 409 stale version /
    superseded finding / illegal transition, 422 for a system-only target status."""
    if status not in USER_STATUSES:
        raise ApiProblem(
            422, "validation-error", "Validation error",
            "status must be one of open, confirmed, dismissed",
        )  # fmt: skip
    finding = lock_and_refresh_finding(session, finding_id)
    try:
        return _apply_status(session, finding, status, comment, expected_version, actor)
    except ApiProblem:
        session.rollback()  # release the project lock promptly
        raise


def lock_and_refresh_finding(session: Session, finding_id: uuid.UUID) -> ValidationFinding:
    """Take the project validation lock, re-read the finding and require its run to be the latest.

    The lock is transaction-scoped: it is held until the caller commits or rolls back, so a
    concurrent ``run_validation`` either runs entirely before (-> 409 here) or entirely after
    (-> it carries this change forward). 404 unknown finding, 409 superseded.
    """
    probe = session.get(ValidationFinding, finding_id)
    if probe is None:
        raise ApiProblem(404, "not-found", "Finding not found")
    _lock_project(session, probe.project_id)
    finding = session.get(ValidationFinding, finding_id, populate_existing=True)
    if finding is None:
        raise ApiProblem(404, "not-found", "Finding not found")
    latest = latest_run(session, finding.project_id)
    if latest is None or latest.id != finding.validation_run_id:
        session.rollback()
        raise ApiProblem(
            409, "finding-superseded", "Finding superseded",
            "The finding belongs to an older validation run; reload the findings",
        )  # fmt: skip
    return finding


def _apply_status(
    session: Session,
    finding: ValidationFinding,
    status: str,
    comment: str | None,
    expected_version: int,
    actor: str,
) -> ValidationFinding:
    if finding.version != expected_version:
        raise ApiProblem(
            409, "finding-conflict", "Finding conflict",
            "The finding was changed since you loaded it", current_version=finding.version,
        )  # fmt: skip
    if status not in USER_TRANSITIONS.get(finding.status, frozenset()):
        raise ApiProblem(
            409, "illegal-transition", "Illegal transition",
            f"Cannot change status from {finding.status} to {status}",
        )  # fmt: skip
    old = finding.status
    res = session.execute(
        update(ValidationFinding)
        .where(ValidationFinding.id == finding.id, ValidationFinding.version == expected_version)
        .values(status=status, version=expected_version + 1)
    )
    if cast(CursorResult[Any], res).rowcount != 1:  # lost a race between the check and the UPDATE
        session.rollback()
        raise ApiProblem(
            409, "finding-conflict", "Finding conflict", "The finding was changed concurrently"
        )
    add_event(
        session, finding.id, _next_seq(session, finding.id), "status_changed", old, status,
        actor, comment,
    )  # fmt: skip
    session.commit()
    session.refresh(finding)
    return finding
