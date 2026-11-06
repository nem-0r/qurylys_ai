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
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, cast

from sqlalchemy import CursorResult, Engine, func, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, joinedload

from qurylys.core.errors import ApiProblem
from qurylys.db.ids import new_id
from qurylys.db.models import (
    BoqLine,
    Document,
    ExtractedField,
    ExtractionRun,
    FieldEvidence,
    FieldReview,
    FindingBoqLine,
    FindingEvent,
    FindingField,
    JobAttempt,
    ProcessingJob,
    ValidationFinding,
    ValidationRun,
)
from qurylys.db.project_inputs import lock_project_inputs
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


# A reprocess that only partly worked leaves the PREVIOUS conclusions unverifiable for these
# rule groups: a finding that is not reproduced there is "not re-checked", never "corrected".
_INCOMPLETE_GROUPS = {"boq": ("boq", "compare"), "contract": ("contract", "compare")}


@dataclass
class _Batch:
    """Everything the rules need, loaded with a fixed number of queries (no per-row reads)."""

    docs: list[Document]
    run_of: dict[uuid.UUID, uuid.UUID]
    fields: dict[uuid.UUID, list[ExtractedField]]  # run id -> fields
    latest: dict[tuple[uuid.UUID, str], FieldReview]  # (document, field_name) -> newest review
    evidence: dict[uuid.UUID, list[FieldEvidence]]  # field id -> evidence (page loaded)
    lines: dict[uuid.UUID, list[BoqLine]]  # run id -> lines (page loaded)
    incomplete: list[dict[str, Any]]
    incomplete_groups: set[str]


def _input_manifest(batch: _Batch) -> dict[str, Any]:
    """Identity of immutable extraction inputs and append-only human decisions.

    Persisted with the result so the exact source generations remain inspectable.
    Sorted lists make comparison independent of database row order.
    """
    return {
        "documents": sorted(
            [str(doc.id), doc.doc_type, str(batch.run_of.get(doc.id) or "")] for doc in batch.docs
        ),
        "reviews": sorted(
            [str(doc_id), field_name, review.seq]
            for (doc_id, field_name), review in batch.latest.items()
        ),
        "incomplete": sorted(batch.incomplete, key=lambda item: str(item["document_id"])),
    }


class StaleValidationInputs(RuntimeError):
    """An input changed while pure rules were evaluating; publish no conclusions."""


def _load_batch(session: Session, project_id: uuid.UUID) -> _Batch:
    docs = list(
        session.scalars(
            select(Document)
            .where(Document.project_id == project_id)
            .order_by(Document.created_at, Document.id)
        )
    )
    ids = [d.id for d in docs]
    run_of: dict[uuid.UUID, uuid.UUID] = {}
    if ids:
        for doc_id, run_id in session.execute(
            select(ProcessingJob.document_id, ProcessingJob.current_run_id)
            .where(ProcessingJob.document_id.in_(ids), ProcessingJob.current_run_id.is_not(None))
            .order_by(
                ProcessingJob.document_id,
                ProcessingJob.created_at.desc(),
                ProcessingJob.id.desc(),
            )
            .ext(distinct_on(ProcessingJob.document_id))
        ):
            if doc_id is not None and run_id is not None:
                run_of[doc_id] = run_id
    boq_docs = {d.id for d in docs if d.doc_type == "boq"}
    field_docs = [d.id for d in docs if d.doc_type != "boq" and d.id in run_of]
    fields: dict[uuid.UUID, list[ExtractedField]] = {}
    latest: dict[tuple[uuid.UUID, str], FieldReview] = {}
    evidence: dict[uuid.UUID, list[FieldEvidence]] = {}
    if field_docs:
        for f in session.scalars(
            select(ExtractedField).where(
                ExtractedField.extraction_run_id.in_([run_of[i] for i in field_docs])
            )
        ):
            fields.setdefault(f.extraction_run_id, []).append(f)
        for r in session.scalars(
            select(FieldReview)
            .where(FieldReview.document_id.in_(field_docs))
            .order_by(FieldReview.document_id, FieldReview.field_name, FieldReview.seq.desc())
            .ext(distinct_on(FieldReview.document_id, FieldReview.field_name))
        ):
            latest[(r.document_id, r.field_name)] = r
        field_ids = [f.id for fs in fields.values() for f in fs]
        if field_ids:
            for e in session.scalars(
                select(FieldEvidence)
                .where(FieldEvidence.extracted_field_id.in_(field_ids))
                .options(joinedload(FieldEvidence.page))
                .order_by(FieldEvidence.id)
            ):
                evidence.setdefault(e.extracted_field_id, []).append(e)
    lines: dict[uuid.UUID, list[BoqLine]] = {}
    boq_runs = [run_of[i] for i in boq_docs if i in run_of]
    if boq_runs:
        for ln in session.scalars(
            select(BoqLine)
            .where(BoqLine.extraction_run_id.in_(boq_runs))
            .options(joinedload(BoqLine.page))
            .order_by(BoqLine.extraction_run_id, BoqLine.row_index)
        ):
            lines.setdefault(ln.extraction_run_id, []).append(ln)

    incomplete: list[dict[str, Any]] = []
    groups: set[str] = set()
    kinds = {d.id: d.doc_type for d in docs if d.doc_type in ("boq", "contract")}
    by_run = {run: doc for doc, run in run_of.items() if doc in kinds}
    if by_run:
        for run_id, errors in session.execute(
            select(ExtractionRun.id, JobAttempt.error)
            .join(JobAttempt, JobAttempt.id == ExtractionRun.job_attempt_id)
            .where(ExtractionRun.id.in_(list(by_run)), ExtractionRun.status == "partial")
        ):
            doc_id = by_run[run_id]
            kind = kinds[doc_id]
            # A failed LLM fallback can lose values that an earlier run supplied.
            # Their disappearance is missing evidence, not a successful correction.
            stages = sorted(set(errors or {}))
            if kind == "boq":
                stages = [st for st in stages if st == "tables"]
            if not stages:
                continue
            groups.update(_INCOMPLETE_GROUPS[kind])
            incomplete.append(
                {"document_id": str(doc_id), "extraction_run_id": str(run_id), "stages": stages}
            )
    return _Batch(docs, run_of, fields, latest, evidence, lines, incomplete, groups)


def _contract_of(b: _Batch, doc: Document, *, supplementary: bool = False) -> ContractDoc:
    run_id = b.run_of.get(doc.id)
    if run_id is None:
        return ContractDoc(doc.id, doc.filename_original)
    values: dict[str, str | None] = {}
    ids: dict[str, uuid.UUID] = {}
    evidence: dict[str, list[dict[str, Any]]] = {}
    unlocated: list[tuple[str, str | None]] = []
    for f in b.fields.get(run_id, []):
        ids[f.field_name] = f.id
        latest = b.latest.get((doc.id, f.field_name))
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
            for e in b.evidence.get(f.id, [])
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


def _boq_of(b: _Batch, doc: Document) -> BoqDoc:
    run_id = b.run_of.get(doc.id)
    if run_id is None:
        return BoqDoc(doc.id, doc.filename_original, ())
    dims: dict[int, tuple[float, float]] = {}
    lines: list[LineIn] = []
    for r in b.lines.get(run_id, []):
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


def _inputs_of(b: _Batch) -> tuple[list[BoqDoc], list[ContractDoc]]:
    boqs = [_boq_of(b, d) for d in b.docs if d.doc_type == "boq"]
    contracts = [_contract_of(b, d) for d in b.docs if d.doc_type == "contract"]
    # Documents uploaded without a type ("unknown") may still carry model-extracted fields whose
    # source was not found: those need the review warning too, but nothing else.
    for d in b.docs:
        if d.doc_type in ("boq", "contract"):
            continue
        extra = _contract_of(b, d, supplementary=True)
        if extra.llm_unlocated:
            contracts.append(extra)
    return boqs, contracts


def load_inputs(session: Session, project_id: uuid.UUID) -> tuple[list[BoqDoc], list[ContractDoc]]:
    return _inputs_of(_load_batch(session, project_id))


@contextmanager
def _snapshot_reader(session: Session) -> Iterator[Session]:
    """A read-only REPEATABLE READ view of the database for one validation pass.

    Called AFTER the project lock is held, so the snapshot is taken after any validation we
    waited for has committed. Input writers share the separate publication guard,
    acquired only before the final snapshot. During evaluation READ COMMITTED could
    mix values from before and after a concurrent correction. The
    snapshot is a separate connection: the caller's transaction (and its lock) stays untouched.
    """
    bind = session.get_bind()
    if not isinstance(bind, Engine):  # a caller-managed connection: read through it as-is
        yield session
        return
    with bind.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        reader = Session(bind=conn, expire_on_commit=False)
        try:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            yield reader
        finally:
            reader.close()
            conn.rollback()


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


def _carry_forward(
    session: Session, run: ValidationRun, old: ValidationFinding
) -> ValidationFinding:
    """Re-create an unverifiable finding in the new run with its status, flagged as not
    re-checked (its input was incomplete), so it neither disappears nor is declared fixed."""
    f = ValidationFinding(
        id=new_id(),
        validation_run_id=run.id,
        project_id=run.project_id,
        document_id=old.document_id,
        category=old.category,
        severity=old.severity,
        rule_id=old.rule_id,
        subject_key=old.subject_key,
        explanation=old.explanation,
        expected=old.expected,
        actual=old.actual,
        details={**old.details, "not_rechecked": True},
        affected_fields=list(old.affected_fields),
        affected_lines=list(old.affected_lines),
        evidence=list(old.evidence),
        fingerprint=old.fingerprint,
        status=old.status,
        version=1,
        previous_finding_id=old.id,
    )
    session.add(f)
    session.flush()
    add_event(session, f.id, 1, "created", None, OPEN, "system", None)
    if f.status != OPEN:
        add_event(
            session, f.id, 2, "carried_over", OPEN, f.status, "system",
            f"перенесено из предыдущей проверки (finding {old.id})",
        )  # fmt: skip
    for lid in session.scalars(
        select(FindingBoqLine.boq_line_id).where(FindingBoqLine.finding_id == old.id)
    ):
        session.add(FindingBoqLine(finding_id=f.id, boq_line_id=lid))
    for fid in session.scalars(
        select(FindingField.extracted_field_id).where(FindingField.finding_id == old.id)
    ):
        session.add(FindingField(finding_id=f.id, extracted_field_id=fid))
    return f


def _persist(
    session: Session,
    run: ValidationRun,
    prev_run_id: uuid.UUID | None,
    result: EvalResult,
    unverifiable_groups: frozenset[str] = frozenset(),
    incomplete_documents: frozenset[uuid.UUID] | None = None,
) -> list[ValidationFinding]:
    """`incomplete_documents` scopes carry-forward: a finding of a document whose input was
    complete IS re-checked, so it must not be carried just because another document of the
    project was partial. None = legacy behaviour (carry every finding of the group)."""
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
        if _group_of(old.rule_id) in unverifiable_groups and (
            incomplete_documents is None
            or old.document_id is None
            or old.document_id in incomplete_documents
            or _group_of(old.rule_id) == "compare"
        ):
            # the input of that group is incomplete (partial reprocess): "not reproduced" does
            # not mean "corrected" - keep the finding, flagged as not re-checked
            created.append(_carry_forward(session, run, old))
            continue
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


STALE_RETRIES = 2  # extra evaluations with a fresh snapshot before giving up
STALE_ERROR_CODE = "stale_inputs"  # prefix of ValidationRun.error; exposed as `error_code`


def _failed_run(
    session: Session, project_id: uuid.UUID, run_id: uuid.UUID, cfg: ValidationConfig, error: str
) -> ValidationRun:
    session.rollback()
    _lock_project(session, project_id)
    run = ValidationRun(
        id=run_id,
        project_id=project_id,
        status="failed",
        rules_version=RULES_VERSION,
        config=cfg.as_json(),
        error=error[:1000],
        created_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
    )
    session.add(run)
    session.commit()
    return run


def run_validation(
    session: Session, project_id: uuid.UUID, config: ValidationConfig | None = None
) -> ValidationRun:
    """Validate the project (BoQ checks + contract/BoQ comparison). Commits.

    If inputs change while the pure rules evaluate, the evaluation is repeated (up to
    STALE_RETRIES times) against a fresh snapshot. Still stale after that: the run is persisted
    as failed with error code `stale_inputs` (distinct from rule/system failures).
    """
    cfg = config or ValidationConfig()
    attempt = 0
    while True:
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
            with _snapshot_reader(session) as reader:
                batch = _load_batch(reader, project_id)
                manifest = _input_manifest(batch)
            boqs, contracts = _inputs_of(batch)
            result = evaluate(boqs, contracts, cfg)
            lock_project_inputs(session, project_id)
            # Guard stays held through _persist and commit; input writers cannot cross
            # the final snapshot/publication boundary.
            # A fresh independent snapshot is essential: the writer/ORM identity map may
            # still contain old documents and decisions from the first snapshot.
            with _snapshot_reader(session) as reader:
                if _input_manifest(_load_batch(reader, project_id)) != manifest:
                    raise StaleValidationInputs("inputs changed during validation; run again")
            findings = _persist(
                session,
                run,
                prev_run_id,
                result,
                frozenset(batch.incomplete_groups),
                frozenset(uuid.UUID(i["document_id"]) for i in batch.incomplete),
            )
            break
        except StaleValidationInputs as exc:
            if attempt < STALE_RETRIES:  # release locks/run row; re-read everything
                session.rollback()
                attempt += 1
                continue
            return _failed_run(
                session,
                project_id,
                run.id,
                cfg,
                f"{STALE_ERROR_CODE}: {exc} (after {attempt + 1} attempts)",
            )
        except Exception as exc:  # recorded as FAILED, never a silent pass (BP-05 F3)
            return _failed_run(session, project_id, run.id, cfg, f"{type(exc).__name__}: {exc}")
    run.inputs_hash = result.inputs_hash
    run.counts = {**count_findings(findings), "failed_groups": result.failed_groups}
    run.counts["input_manifest"] = manifest
    if batch.incomplete:
        run.counts = {**run.counts, "incomplete_inputs": batch.incomplete}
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


_SEVERITY_RANK = {"info": 0, "warning": 1, "error": 2}


def field_validation_statuses(
    session: Session,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    extraction_run_id: uuid.UUID,
    fields: Sequence[ExtractedField],
    review_seq: Mapping[str, int],
) -> dict[uuid.UUID, str]:
    """Per-field badge: ok | warning | error | unchecked, with a fixed number of queries.

    Based on the newest COMPLETED validation run. A field is "unchecked" when there is no such
    run or the run's input manifest differs from the field's current inputs (other extraction
    run of the document, or another review seq): its conclusions are then stale. Otherwise the
    most severe open/confirmed finding of that run wins; findings link to fields via the link
    table (possibly of an older extraction run: matched by field_name) or by document_id +
    affected_fields.
    """
    unchecked = {f.id: "unchecked" for f in fields}
    run = session.scalar(
        select(ValidationRun)
        .where(ValidationRun.project_id == project_id, ValidationRun.status == "completed")
        .order_by(ValidationRun.created_at.desc(), ValidationRun.id.desc())
        .limit(1)
    )
    manifest = (run.counts or {}).get("input_manifest") if run is not None else None
    if run is None or not isinstance(manifest, dict):
        return unchecked
    if [str(document_id), str(extraction_run_id)] not in [
        [d[0], d[2]] for d in manifest.get("documents", []) if len(d) == 3
    ]:
        return unchecked
    seen_seq = {
        name: int(seq) for doc, name, seq in manifest.get("reviews", []) if doc == str(document_id)
    }
    worst: dict[str, int] = {}
    live = ("open", "confirmed")
    for severity, names in session.execute(
        select(ValidationFinding.severity, ValidationFinding.affected_fields).where(
            ValidationFinding.validation_run_id == run.id,
            ValidationFinding.document_id == document_id,
            ValidationFinding.status.in_(live),
        )
    ):
        for name in names:
            worst[name] = max(worst.get(name, 0), _SEVERITY_RANK[severity])
    for severity, name in session.execute(
        select(ValidationFinding.severity, ExtractedField.field_name)
        .join(FindingField, FindingField.finding_id == ValidationFinding.id)
        .join(ExtractedField, ExtractedField.id == FindingField.extracted_field_id)
        .join(ExtractionRun, ExtractionRun.id == ExtractedField.extraction_run_id)
        .where(
            ValidationFinding.validation_run_id == run.id,
            ValidationFinding.status.in_(live),
            ExtractionRun.document_id == document_id,
        )
    ):
        worst[name] = max(worst.get(name, 0), _SEVERITY_RANK[severity])
    out: dict[uuid.UUID, str] = {}
    for f in fields:
        if seen_seq.get(f.field_name, 0) != review_seq.get(f.field_name, 0):
            out[f.id] = "unchecked"
            continue
        rank = worst.get(f.field_name, 0)
        out[f.id] = "error" if rank == 2 else "warning" if rank == 1 else "ok"
    return out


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
