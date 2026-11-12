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
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, NamedTuple, Protocol, cast

from sqlalchemy import CursorResult, Engine, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, joinedload

from qurylys.core.errors import ApiProblem
from qurylys.core.table_coverage import (
    COVERAGE_KEY,
    legacy_unread_pages,
    to_ranges,
    unread_pages,
)
from qurylys.db.ids import new_id
from qurylys.db.models import (
    BoqLine,
    Document,
    DocumentPage,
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
    "field": "contract",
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
    # BoQ document -> pages not read for tables; None value = reason unknown (carry everything)
    unread_pages: dict[uuid.UUID, frozenset[int] | None] = field(default_factory=dict)


def _manifest_inputs(manifest: Mapping[str, Any] | None) -> dict[str, str]:
    """document id -> extraction run id the validation was given (manifest "documents")."""
    docs = (manifest or {}).get("documents") or []
    return {str(d[0]): str(d[2]) for d in docs if len(d) >= 3 and d[2]}


def _origin_inputs(
    session: Session, prev: Mapping[str, ValidationFinding], prev_inputs: Mapping[str, str]
) -> dict[uuid.UUID, str]:
    """old finding id -> extraction run its rule actually evaluated.

    A produced finding was evaluated on the previous run's input. A carried one keeps the
    input it was produced on (`details.input_run`); older carried rows without it are traced
    back through `previous_finding_id` to the run that produced them."""
    out: dict[uuid.UUID, str] = {}
    for old in prev.values():
        if old.document_id is None:
            continue
        details = old.details or {}
        if not details.get("not_rechecked"):
            run_of = prev_inputs.get(str(old.document_id))
        elif details.get("input_run"):
            run_of = str(details["input_run"])
        else:
            run_of = _traced_input(session, old)
        if run_of:
            out[old.id] = run_of
    return out


def _traced_input(session: Session, old: ValidationFinding) -> str | None:
    cur: ValidationFinding | None = old
    for _ in range(1000):  # carried chains are short; the bound only guards against cycles
        if cur is None or not (cur.details or {}).get("not_rechecked"):
            break
        cur = (
            session.get(ValidationFinding, cur.previous_finding_id)
            if cur.previous_finding_id
            else None
        )
    if cur is None or (cur.details or {}).get("not_rechecked"):
        return None
    counts = session.scalar(
        select(ValidationRun.counts).where(ValidationRun.id == cur.validation_run_id)
    )
    return _manifest_inputs((counts or {}).get("input_manifest")).get(str(cur.document_id))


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
    # Field rows of every document: BoQ headers carry fields too (e.g. the customer), and their
    # review flags must not be dropped silently.
    field_docs = [d.id for d in docs if d.id in run_of]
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
    unread: dict[uuid.UUID, frozenset[int] | None] = {}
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
            stages = sorted(set(errors or {}) - {COVERAGE_KEY})
            if kind == "boq":
                stages = [st for st in stages if st == "tables"]
            if not stages:
                continue
            groups.update(_INCOMPLETE_GROUPS[kind])
            entry: dict[str, Any] = {
                "document_id": str(doc_id),
                "extraction_run_id": str(run_id),
                "stages": stages,
            }
            if kind == "boq":
                pages = _unread_pages_of(errors or {})
                unread[doc_id] = pages
                if pages is not None:
                    entry["unread_pages"] = to_ranges(pages)
            incomplete.append(entry)
    return _Batch(docs, run_of, fields, latest, evidence, lines, incomplete, groups, unread)


def _unread_pages_of(errors: Mapping[str, Any]) -> frozenset[int] | None:
    """Pages not read for tables: the structured field first, the known message formats as a
    fallback for runs persisted before it existed, else None (unknown)."""
    if COVERAGE_KEY in errors:
        return unread_pages(errors[COVERAGE_KEY])
    message = errors.get("tables")
    return legacy_unread_pages(message) if isinstance(message, str) else None


def _contract_of(b: _Batch, doc: Document, *, supplementary: bool = False) -> ContractDoc:
    run_id = b.run_of.get(doc.id)
    if run_id is None:
        return ContractDoc(doc.id, doc.filename_original)
    values: dict[str, str | None] = {}
    ids: dict[str, uuid.UUID] = {}
    evidence: dict[str, list[dict[str, Any]]] = {}
    unlocated: list[tuple[str, str | None]] = []
    flagged: list[tuple[str, tuple[str, ...]]] = []
    for f in b.fields.get(run_id, []):
        ids[f.field_name] = f.id
        latest = b.latest.get((doc.id, f.field_name))
        values[f.field_name] = review_service.effective_value(f, latest)
        # Any human decision on the field (approve / correct / reject) settles the question.
        if f.method == "llm" and f.evidence_status == "unlocated" and latest is None:
            unlocated.append((f.field_name, f.normalized_value))
        if f.flags and latest is None:
            flagged.append((f.field_name, tuple(f.flags)))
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
        field_flags=tuple(sorted(flagged)),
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
    # Estimates and documents uploaded without a type ("unknown") may still carry fields whose
    # source was not found or that extraction flagged: those need the field-level review findings
    # too, but never take part in the contract <-> BoQ comparison.
    for d in b.docs:
        if d.doc_type == "contract":
            continue
        extra = _contract_of(b, d, supplementary=True)
        if extra.llm_unlocated or extra.field_flags:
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


# Findings produced from a single line (or a duplicate group) whose truth does not depend on the
# rest of the BoQ being complete. Totals, subtotals, VAT, sums, no_lines and compare.* depend on
# completeness and always keep the conservative carry-forward.
_PAGE_LOCAL_RULES = frozenset(
    {
        "boq.line_arithmetic",
        "boq.line_arithmetic_thousand",
        "boq.missing_value",
        "boq.unparseable_number",
        "boq.number_ambiguous",
        "boq.nonpositive",
        "boq.unknown_unit",
        "boq.duplicate_code",
    }
)

_CHUNK = 5000  # ids per IN (...) list / per bulk statement group


def _chunks[T](items: Sequence[T], size: int = _CHUNK) -> Iterator[Sequence[T]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class _Created(NamedTuple):
    """What ``run_validation`` needs to count a persisted finding (no ORM object is kept)."""

    category: str
    severity: str
    status: str


class _HasCounts(Protocol):
    @property
    def category(self) -> str: ...
    @property
    def severity(self) -> str: ...
    @property
    def status(self) -> str: ...


def _event_row(
    finding_id: uuid.UUID,
    seq: int,
    event_type: str,
    from_status: str | None,
    to_status: str,
    comment: str | None,
) -> dict[str, Any]:
    return {
        "id": new_id(),
        "finding_id": finding_id,
        "seq": seq,
        "event_type": event_type,
        "from_status": from_status,
        "to_status": to_status,
        "actor": "system",
        "comment": comment,
    }


def _carried_row(
    run: ValidationRun, old: ValidationFinding, input_run: str | None = None
) -> dict[str, Any]:
    """A finding of the new run that re-creates an unverifiable old one, flagged as not
    re-checked (its input was incomplete), so it neither disappears nor is declared fixed."""
    return {
        "id": new_id(),
        "validation_run_id": run.id,
        "project_id": run.project_id,
        "document_id": old.document_id,
        "category": old.category,
        "severity": old.severity,
        "rule_id": old.rule_id,
        "subject_key": old.subject_key,
        "provenance": old.provenance,
        "explanation": old.explanation,
        "expected": old.expected,
        "actual": old.actual,
        "details": {
            **old.details,
            "not_rechecked": True,
            **({"input_run": input_run} if input_run else {}),
        },
        "affected_fields": list(old.affected_fields),
        "affected_lines": list(old.affected_lines),
        "evidence": list(old.evidence),
        "fingerprint": old.fingerprint,
        "status": old.status,
        "version": 1,
        "previous_finding_id": old.id,
    }


def _rule_name(rule_id: str) -> str:
    """'boq.line_arithmetic.v1' -> 'boq.line_arithmetic' (rule ids carry a version suffix)."""
    head, _, tail = rule_id.rpartition(".")
    return head if head and tail[:1] == "v" and tail[1:].isdigit() else rule_id


def _on_read_pages_only(
    session: Session,
    prev: Mapping[str, ValidationFinding],
    seen: set[str],
    failed: set[str],
    unverifiable_groups: frozenset[str],
    unread_pages: Mapping[uuid.UUID, frozenset[int] | None] | None,
) -> set[uuid.UUID]:
    """Old per-line BoQ findings that would be carried only because their document is partial
    but whose lines ALL lie on pages that were read: they can be re-checked normally."""
    if not unread_pages or "boq" not in unverifiable_groups or "boq" in failed:
        return set()
    candidates: dict[uuid.UUID, frozenset[int]] = {}
    for key, old in prev.items():
        if key in seen or old.status not in ("open", "confirmed"):
            continue
        if _rule_name(old.rule_id) not in _PAGE_LOCAL_RULES or old.document_id is None:
            continue
        pages = unread_pages.get(old.document_id)
        if pages is not None:
            candidates[old.id] = pages
    if not candidates:
        return set()
    line_pages: dict[uuid.UUID, set[int]] = {}
    for chunk in _chunks(list(candidates)):
        for fid, page_no in session.execute(
            select(FindingBoqLine.finding_id, DocumentPage.page_no)
            .join(BoqLine, BoqLine.id == FindingBoqLine.boq_line_id)
            .join(DocumentPage, DocumentPage.id == BoqLine.document_page_id)
            .where(FindingBoqLine.finding_id.in_(chunk))
        ):
            line_pages.setdefault(fid, set()).add(page_no)
    # no resolvable line (nothing linked) = cannot localise = carry
    return {fid for fid, pg in line_pages.items() if pg.isdisjoint(candidates[fid])}


def _persist(
    session: Session,
    run: ValidationRun,
    prev_run_id: uuid.UUID | None,
    result: EvalResult,
    unverifiable_groups: frozenset[str] = frozenset(),
    incomplete_documents: frozenset[uuid.UUID] | None = None,
    unread_pages: Mapping[uuid.UUID, frozenset[int] | None] | None = None,
    current_inputs: Mapping[str, str] | None = None,
) -> list[_Created]:
    """`current_inputs` (document id -> extraction run being validated) lets carry-forward tell
    a rule change from missing input: an old finding whose rule already evaluated this very
    extraction run and that is not reproduced now disappeared because the rules changed, so it
    is resolved instead of carried. Carried rows record the run they were produced on.

    `incomplete_documents` scopes carry-forward: a finding of a document whose input was
    complete IS re-checked, so it must not be carried just because another document of the
    project was partial. None = legacy behaviour (carry every finding of the group).

    `unread_pages` makes it page-aware for BoQ documents: a per-line finding of a document with a
    known unread-page set is carried only if one of its lines lies on an unread page; all other
    findings (document-level, compare, unknown reason) keep the conservative carry-forward.

    All writes are bulk (ids are generated client-side): a constant number of statements per
    ~5000 rows instead of several per finding, so the project lock is held briefly."""
    prev: dict[str, ValidationFinding] = {}
    if prev_run_id is not None:
        prev = {
            f.subject_key: f
            for f in session.scalars(
                select(ValidationFinding).where(ValidationFinding.validation_run_id == prev_run_id)
            )
        }
    finding_rows: list[dict[str, Any]] = []
    event_rows: list[dict[str, Any]] = []
    boq_links: list[dict[str, Any]] = []
    field_links: list[dict[str, Any]] = []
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
        fid = new_id()
        finding_rows.append(
            {
                "id": fid,
                "validation_run_id": run.id,
                "project_id": run.project_id,
                "document_id": d.document_id,
                "category": d.category,
                "severity": d.severity,
                "rule_id": d.rule_id,
                "subject_key": d.subject_key,
                "provenance": "rule",
                "explanation": d.explanation,
                "expected": d.expected,
                "actual": d.actual,
                "details": json.loads(json.dumps(d.details, default=str)),
                "affected_fields": list(d.affected_fields),
                "affected_lines": list(d.affected_lines),
                "evidence": list(d.evidence),
                "fingerprint": fp,
                "status": status,
                "version": 1,
                "previous_finding_id": old.id if old else None,
            }
        )
        event_rows.append(_event_row(fid, 1, "created", None, OPEN, note))
        if status != OPEN:
            event_rows.append(
                _event_row(
                    fid,
                    2,
                    "carried_over",
                    OPEN,
                    status,
                    f"перенесено из предыдущей проверки (finding {old.id if old else ''})",
                )
            )
        boq_links.extend(
            {"finding_id": fid, "boq_line_id": lid} for lid in dict.fromkeys(d.line_ids)
        )
        field_links.extend(
            {"finding_id": fid, "extracted_field_id": x} for x in dict.fromkeys(d.field_ids)
        )

    # Findings that are no longer produced are closed by the system, never deleted.
    failed = set(result.failed_groups)
    to_resolve: list[ValidationFinding] = []
    carried: list[tuple[uuid.UUID, uuid.UUID]] = []  # (old finding id, new finding id)
    origin: dict[uuid.UUID, str] = {}
    if prev_run_id is not None and current_inputs is not None:
        prev_counts = session.scalar(
            select(ValidationRun.counts).where(ValidationRun.id == prev_run_id)
        )
        origin = _origin_inputs(
            session, prev, _manifest_inputs((prev_counts or {}).get("input_manifest"))
        )
    recheck = _on_read_pages_only(session, prev, seen, failed, unverifiable_groups, unread_pages)
    for key, old in prev.items():
        if key in seen or old.status not in ("open", "confirmed"):
            continue
        if _group_of(old.rule_id) in failed:
            continue  # that group did not run to completion: no conclusion about it
        if (
            _group_of(old.rule_id) in unverifiable_groups
            and (
                incomplete_documents is None
                or old.document_id is None
                or old.document_id in incomplete_documents
                or _group_of(old.rule_id) == "compare"
            )
            and old.id not in recheck
            and not (
                _group_of(old.rule_id) != "compare"
                and old.id in origin
                and origin[old.id] == (current_inputs or {}).get(str(old.document_id))
            )
        ):
            # the input of that group is incomplete (partial reprocess): "not reproduced" does
            # not mean "corrected" - keep the finding, flagged as not re-checked
            row = _carried_row(run, old, origin.get(old.id))
            finding_rows.append(row)
            fid = row["id"]
            event_rows.append(_event_row(fid, 1, "created", None, OPEN, None))
            if old.status != OPEN:
                event_rows.append(
                    _event_row(
                        fid,
                        2,
                        "carried_over",
                        OPEN,
                        old.status,
                        f"перенесено из предыдущей проверки (finding {old.id})",
                    )
                )
            carried.append((old.id, fid))
            continue
        to_resolve.append(old)

    if carried:
        new_of = dict(carried)
        old_ids = list(new_of)
        for chunk in _chunks(old_ids):
            for old_id, lid in session.execute(
                select(FindingBoqLine.finding_id, FindingBoqLine.boq_line_id).where(
                    FindingBoqLine.finding_id.in_(chunk)
                )
            ):
                boq_links.append({"finding_id": new_of[old_id], "boq_line_id": lid})
            for old_id, xid in session.execute(
                select(FindingField.finding_id, FindingField.extracted_field_id).where(
                    FindingField.finding_id.in_(chunk)
                )
            ):
                field_links.append({"finding_id": new_of[old_id], "extracted_field_id": xid})

    if to_resolve:
        resolve_ids = [f.id for f in to_resolve]
        next_seq: dict[uuid.UUID, int] = {}
        for chunk in _chunks(resolve_ids):
            for fid, top in session.execute(
                select(FindingEvent.finding_id, func.max(FindingEvent.seq))
                .where(FindingEvent.finding_id.in_(chunk))
                .group_by(FindingEvent.finding_id)
            ):
                next_seq[fid] = (top or 0) + 1
        event_rows.extend(
            _event_row(
                f.id,
                next_seq.get(f.id, 1),
                "auto_resolved",
                f.status,
                "resolved_by_correction",
                "условие не выявляется при повторной проверке (данные исправлены)",
            )
            for f in to_resolve
        )

    # Parents before children (FKs); each call is a single executemany.
    if finding_rows:
        session.execute(insert(ValidationFinding), finding_rows)
    if event_rows:
        session.execute(insert(FindingEvent), event_rows)
    if boq_links:
        session.execute(insert(FindingBoqLine), boq_links)
    if field_links:
        session.execute(insert(FindingField), field_links)
    for chunk in _chunks([f.id for f in to_resolve]):
        session.execute(
            update(ValidationFinding)
            .where(ValidationFinding.id.in_(chunk))
            .values(status="resolved_by_correction", version=ValidationFinding.version + 1)
            .execution_options(synchronize_session="fetch")
        )
    session.flush()
    return [_Created(r["category"], r["severity"], r["status"]) for r in finding_rows]


def count_findings(findings: Sequence[_HasCounts]) -> dict[str, Any]:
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
                batch.unread_pages,
                _manifest_inputs(manifest),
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
