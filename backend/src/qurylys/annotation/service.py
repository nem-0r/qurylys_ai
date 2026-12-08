"""Annotation tasks: creation, assignments, forms, append-only labels, resolution, agreement.

All writes are INSERTs (labels are append-only, enforced by a DB trigger). Gold is derived,
never stored: ``load_state`` resolves every unit from the latest submitted labels.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.annotation import dto
from qurylys.annotation.sampling import sample_pages
from qurylys.annotation.schemas import (
    BOQ_LABEL_FIELDS,
    BOQ_ROW_KINDS,
    BOQ_V1,
    CATEGORICAL_FIELDS,
    CONTRACT_V1,
    NOT_PRESENT_DECISION,
    SCHEMA_DOC_TYPE,
    field_names,
    fields_for,
    label_canonical,
    parse_line_key,
    value_error,
)
from qurylys.core.errors import ApiProblem
from qurylys.db.annotation_models import (
    AnnotationAssignment,
    AnnotationLabel,
    AnnotationTask,
    AnnotationTaskDocument,
)
from qurylys.db.ids import new_id
from qurylys.db.models import Document, Project
from qurylys.evaluation.agreement import cohen_kappa
from qurylys.evaluation.normalize import NORMALIZATION_VERSION
from qurylys.evaluation.resolution import (
    DISPUTED,
    EXCLUDED,
    FLAG_VALUE,
    PENDING,
    RESOLVED_SINGLE,
    RESOLVED_STATUSES,
    LabelView,
    Resolution,
    resolve_unit,
)

UnitKey = tuple[str, str]  # (field_name, line_key)
MAX_MISSING_LISTED = 50
_DOC_LANGS = ("ru", "kk", "mixed")


def not_found(what: str) -> ApiProblem:
    return ApiProblem(404, "not-found", f"{what} not found")


# --- state -------------------------------------------------------------------------------


@dataclass
class UnitInfo:
    resolution: Resolution
    a: AnnotationLabel | None = None
    b: AnnotationLabel | None = None
    adjudication: AnnotationLabel | None = None


@dataclass
class DocState:
    document: Document
    task_document: AnnotationTaskDocument
    assignments: list[AnnotationAssignment]
    submitted: dict[str, bool]
    units: dict[UnitKey, UnitInfo] = field(default_factory=dict)

    @property
    def disputed(self) -> int:
        return sum(1 for u in self.units.values() if u.resolution.status == DISPUTED)

    @property
    def open_units(self) -> int:
        return sum(1 for u in self.units.values() if u.resolution.status in (DISPUTED, PENDING))

    single: bool = False

    @property
    def status(self) -> str:
        if not self.assignments:
            return "unassigned"
        if not (self.submitted["A"] and (self.single or self.submitted["B"])):
            return "in_progress"
        if self.disputed:
            return "disputed"
        return "in_progress" if self.open_units else "resolved"


@dataclass
class TaskState:
    task: AnnotationTask
    docs: dict[uuid.UUID, DocState]

    @property
    def disputed(self) -> int:
        return sum(d.disputed for d in self.docs.values())

    @property
    def gold_complete(self) -> bool:
        return bool(self.docs) and all(d.status == "resolved" for d in self.docs.values())


def get_task(db: Session, task_id: uuid.UUID) -> AnnotationTask:
    task = db.get(AnnotationTask, task_id)
    if task is None:
        raise not_found("Annotation task")
    return task


def get_task_document(
    db: Session, task: AnnotationTask, document_id: uuid.UUID
) -> tuple[AnnotationTaskDocument, Document]:
    row = db.execute(
        select(AnnotationTaskDocument, Document)
        .join(Document, Document.id == AnnotationTaskDocument.document_id)
        .where(
            AnnotationTaskDocument.task_id == task.id,
            AnnotationTaskDocument.document_id == document_id,
        )
    ).first()
    if row is None:
        raise ApiProblem(404, "document-not-in-task", "Document is not part of this task")
    return row[0], row[1]


def _lock_task_document(db: Session, task: AnnotationTask, document_id: uuid.UUID) -> None:
    """Serialize annotation writers through commit, including their fresh head reads.

    The document membership is frozen, so its row is a stable task/document lock.
    Read-only endpoints do not acquire this lock. All label/assignment writers must.
    """
    found = db.scalar(
        select(AnnotationTaskDocument)
        .where(
            AnnotationTaskDocument.task_id == task.id,
            AnnotationTaskDocument.document_id == document_id,
        )
        .with_for_update()
    )
    if found is None:
        raise ApiProblem(404, "document-not-in-task", "Document is not part of this task")


def is_single(task: AnnotationTask) -> bool:
    return task.annotators_required == 1


def _view(label: AnnotationLabel | None) -> LabelView | None:
    return None if label is None else LabelView(label.flag, label.canonical_value)


def load_state(db: Session, task: AnnotationTask) -> TaskState:
    rows = db.execute(
        select(AnnotationTaskDocument, Document)
        .join(Document, Document.id == AnnotationTaskDocument.document_id)
        .where(AnnotationTaskDocument.task_id == task.id)
        .order_by(Document.filename_original, Document.id)
    ).all()
    assignments: dict[uuid.UUID, list[AnnotationAssignment]] = defaultdict(list)
    for asg in db.scalars(
        select(AnnotationAssignment)
        .where(AnnotationAssignment.task_id == task.id)
        .order_by(AnnotationAssignment.role)
    ):
        assignments[asg.document_id].append(asg)
    sub_heads: dict[tuple[uuid.UUID, str, str, str], AnnotationLabel] = {}
    adj_heads: dict[tuple[uuid.UUID, str, str], AnnotationLabel] = {}
    submitted: set[tuple[uuid.UUID, str]] = set()
    for lab in db.scalars(
        select(AnnotationLabel)
        .where(AnnotationLabel.task_id == task.id)
        .order_by(AnnotationLabel.seq)
    ):
        if lab.role == "adjudicator":
            adj_heads[(lab.document_id, lab.field_name, lab.line_key)] = lab
        elif lab.submitted:
            sub_heads[(lab.document_id, lab.role, lab.field_name, lab.line_key)] = lab
            submitted.add((lab.document_id, lab.role))
    docs: dict[uuid.UUID, DocState] = {}
    for td, document in rows:
        did = document.id
        ds = DocState(
            document,
            td,
            assignments[did],
            {"A": (did, "A") in submitted, "B": (did, "B") in submitted},
            single=is_single(task),
        )
        keys: set[UnitKey] = set()
        if task.schema == CONTRACT_V1:
            keys |= {(f, "") for f in field_names(CONTRACT_V1)}
        keys |= {(f, lk) for (d, r, f, lk) in sub_heads if d == did}
        keys |= {(f, lk) for (d, f, lk) in adj_heads if d == did}
        for key in sorted(keys):
            a = sub_heads.get((did, "A", *key))
            b = sub_heads.get((did, "B", *key))
            adj = adj_heads.get((did, *key))
            res = resolve_unit(
                _view(a),
                _view(b),
                _view(adj),
                a_submitted=ds.submitted["A"],
                b_submitted=ds.submitted["B"],
                single=ds.single,
            )
            ds.units[key] = UnitInfo(res, a, b, adj)
        docs[did] = ds
    return TaskState(task, docs)


# --- DTO assembly ------------------------------------------------------------------------


def progress(state: TaskState) -> dto.Progress:
    docs = state.docs.values()
    return dto.Progress(
        docs=len(state.docs),
        labelled_by_A=sum(d.submitted["A"] for d in docs),
        labelled_by_B=sum(d.submitted["B"] for d in docs),
        disputed=state.disputed,
        resolved=sum(d.status == "resolved" for d in docs),
    )


def task_out(state: TaskState) -> dto.TaskOut:
    t = state.task
    return dto.TaskOut(
        id=t.id,
        name=t.name,
        project_id=t.project_id,
        schema_=t.schema,
        mode=t.mode,
        guideline_version=t.guideline_version,
        status=t.status,
        boq_sample_pages=t.boq_sample_pages,
        annotators_required=1 if t.annotators_required == 1 else 2,
        created_at=t.created_at,
        progress=progress(state),
    )


def task_detail(state: TaskState) -> dto.TaskDetail:
    docs = [
        dto.TaskDocumentOut(
            document_id=ds.document.id,
            filename=ds.document.filename_original,
            doc_type=ds.document.doc_type,
            pages=ds.document.page_count or ds.document.processed_page_count,
            language=ds.document.language if ds.document.language in _DOC_LANGS else "unknown",
            sampled_pages=ds.task_document.sampled_pages,
            assignments=[
                dto.AssignmentOut(
                    id=a.id,
                    document_id=a.document_id,
                    annotator=a.annotator,
                    role=a.role,
                    submitted=ds.submitted[a.role],
                    created_at=a.created_at,
                )
                for a in ds.assignments
            ],
            status=ds.status,
        )
        for ds in state.docs.values()
    ]
    return dto.TaskDetail(**task_out(state).model_dump(by_alias=False), documents=docs)


def label_out(lab: AnnotationLabel) -> dto.LabelOut:
    evidence = None
    if lab.evidence_page_no is not None:
        evidence = dto.Evidence(
            page_no=lab.evidence_page_no,
            bbox=list(lab.evidence_bbox) if lab.evidence_bbox else None,
            text=lab.evidence_text,
        )
    return dto.LabelOut(
        id=lab.id,
        document_id=lab.document_id,
        annotator=lab.annotator,
        role=lab.role,
        field_name=lab.field_name,
        line_key=lab.line_key,
        flag=lab.flag,
        raw_value=lab.raw_value,
        canonical_value=lab.canonical_value,
        evidence=evidence,
        mode=lab.mode,
        guideline_version=lab.guideline_version,
        rationale=lab.rationale,
        comment=lab.comment,
        supersedes_id=lab.supersedes_id,
        submitted=lab.submitted,
        created_at=lab.created_at,
    )


# --- tasks -------------------------------------------------------------------------------


def create_task(db: Session, body: dto.TaskCreate) -> AnnotationTask:
    if db.get(Project, body.project_id) is None:
        raise not_found("Project")
    if len(set(body.document_ids)) != len(body.document_ids):
        raise ApiProblem(422, "duplicate-documents", "document_ids contains duplicates")
    docs = {d.id: d for d in db.scalars(select(Document).where(Document.id.in_(body.document_ids)))}
    expected_type = SCHEMA_DOC_TYPE[body.schema_]
    bad_project = [
        str(i) for i in body.document_ids if i not in docs or docs[i].project_id != body.project_id
    ]
    if bad_project:
        raise ApiProblem(
            422,
            "document-project-mismatch",
            "Documents do not belong to the project",
            detail="every document must exist and belong to project_id",
            document_ids=bad_project,
        )
    bad_type = [str(d.id) for d in docs.values() if d.doc_type not in (expected_type, "unknown")]
    if bad_type:
        raise ApiProblem(
            422,
            "document-type-mismatch",
            "Document type does not match the schema",
            detail=f"schema {body.schema_} needs doc_type {expected_type}",
            document_ids=bad_type,
        )
    task = AnnotationTask(
        id=new_id(),
        project_id=body.project_id,
        name=body.name,
        schema=body.schema_,
        mode=body.mode,
        guideline_version=body.guideline_version,
        boq_sample_pages=body.boq_sample_pages,
        annotators_required=body.annotators_required,
    )
    task_rows: list[AnnotationTaskDocument] = []
    for did in body.document_ids:
        pages: list[int] | None = None
        if body.schema_ == BOQ_V1:
            count = docs[did].page_count or docs[did].processed_page_count
            if not count:
                raise ApiProblem(
                    409,
                    "document-not-inspected",
                    "BoQ page count is unknown",
                    detail="the document has no page count yet; wait for processing",
                    document_ids=[str(did)],
                )
            pages = sample_pages(task.id, did, count, body.boq_sample_pages)
        task_rows.append(
            AnnotationTaskDocument(task_id=task.id, document_id=did, sampled_pages=pages)
        )
    db.add(task)
    db.flush()
    db.add_all(task_rows)
    db.commit()
    return task


def add_assignment(
    db: Session, task: AnnotationTask, body: dto.AssignmentCreate
) -> AnnotationAssignment:
    if is_single(task) and body.role == "B":
        raise ApiProblem(
            422,
            "single-annotator-task",
            "Role B cannot be assigned in a single-annotator task",
            detail="annotators_required=1: only role A labels; adjudication may override",
        )
    _lock_task_document(db, task, body.document_id)
    existing = list(
        db.scalars(
            select(AnnotationAssignment).where(
                AnnotationAssignment.task_id == task.id,
                AnnotationAssignment.document_id == body.document_id,
            )
        )
    )
    if any(a.role == body.role for a in existing):
        raise ApiProblem(
            409, "role-taken", f"Role {body.role} is already assigned for this document"
        )
    if any(a.annotator == body.annotator for a in existing):
        raise ApiProblem(
            409, "annotator-already-assigned", "An annotator cannot hold both roles on a document"
        )
    row = AnnotationAssignment(
        task_id=task.id, document_id=body.document_id, annotator=body.annotator, role=body.role
    )
    db.add(row)
    db.commit()
    return row


def require_assignment(
    db: Session, task: AnnotationTask, document_id: uuid.UUID, annotator: str, role: str
) -> None:
    found = db.scalar(
        select(AnnotationAssignment.id).where(
            AnnotationAssignment.task_id == task.id,
            AnnotationAssignment.document_id == document_id,
            AnnotationAssignment.annotator == annotator,
            AnnotationAssignment.role == role,
        )
    )
    if found is None:
        raise ApiProblem(
            403,
            "not-assigned",
            "Annotator is not assigned to this document with this role",
        )


# --- labels ------------------------------------------------------------------------------


class LabelError(Exception):
    """One rejected label; ``save_labels`` collects them all into a single invalid-label 422."""

    def __init__(self, field_name: str, line_key: str, code: str, message: str) -> None:
        super().__init__(message)
        self.field_name = field_name
        self.line_key = line_key
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {
            "field_name": self.field_name,
            "line_key": self.line_key,
            "code": self.code,
            "message": self.message,
        }


def _invalid_many(errors: list[LabelError]) -> ApiProblem:
    first = errors[0]
    where = f"{first.field_name}{'/' + first.line_key if first.line_key else ''}"
    detail = f"{where}: {first.message}"
    if len(errors) > 1:
        detail += f" (+{len(errors) - 1} more)"
    return ApiProblem(
        422, "invalid-label", "Invalid label", detail=detail, errors=[e.as_dict() for e in errors]
    )


@dataclass(frozen=True)
class _Prepared:
    field_name: str
    line_key: str
    flag: str
    raw_value: str | None
    canonical: str | None
    evidence: dto.Evidence | None
    comment: str | None = None


def _prepare(
    task: AnnotationTask, td: AnnotationTaskDocument, document: Document, li: dto.LabelIn
) -> _Prepared:
    """Validate one label; raises ``LabelError``. Only flag=value labels get value checks."""
    f, lk = li.field_name, li.line_key

    def bad(code: str, message: str) -> LabelError:
        return LabelError(f, lk, code, message)

    if f not in field_names(task.schema):
        raise bad("unknown-field", f"unknown field for schema {task.schema}")
    if task.schema == CONTRACT_V1:
        if lk != "":
            raise bad("invalid-line-key", "contract labels have an empty line_key")
    else:
        parsed = parse_line_key(lk)
        if parsed is None:
            raise bad("invalid-line-key", "line_key must look like 'p2:r5'")
        if parsed[0] not in (td.sampled_pages or []):
            raise bad("page-not-sampled", f"page {parsed[0]} is not in the sampled pages")
    raw = li.raw_value.strip() if li.raw_value is not None else None
    canonical: str | None = None
    if li.flag == FLAG_VALUE:
        if not raw:
            raise bad("value-required", "flag 'value' needs a non-empty raw_value")
        canonical = label_canonical(f, raw)
        if canonical is None:
            hint = f" (one of {', '.join(BOQ_ROW_KINDS)})" if f == "row_kind" else ""
            raise bad("invalid-value", f"value cannot be normalised{hint}")
        problem = value_error(f, raw, canonical)
        if problem is not None:
            raise bad(*problem)
    else:
        raw = None
    pages = document.page_count or document.processed_page_count
    if li.evidence is not None and pages is not None and li.evidence.page_no > pages:
        raise bad("evidence-page", f"evidence page {li.evidence.page_no} exceeds {pages} pages")
    return _Prepared(f, lk, li.flag, raw, canonical, li.evidence, li.comment or None)


def _same_content(lab: AnnotationLabel, p: _Prepared) -> bool:
    ev = p.evidence
    return (
        lab.flag == p.flag
        and lab.raw_value == p.raw_value
        and lab.evidence_page_no == (ev.page_no if ev else None)
        and (list(lab.evidence_bbox) if lab.evidence_bbox else None) == (ev.bbox if ev else None)
        and lab.evidence_text == (ev.text if ev else None)
        and lab.comment == p.comment
    )


def _new_label(
    task: AnnotationTask,
    document_id: uuid.UUID,
    annotator: str,
    role: str,
    p: _Prepared,
    *,
    submitted: bool,
    supersedes: AnnotationLabel | None,
    rationale: str | None = None,
) -> AnnotationLabel:
    ev = p.evidence
    return AnnotationLabel(
        task_id=task.id,
        document_id=document_id,
        annotator=annotator,
        role=role,
        field_name=p.field_name,
        line_key=p.line_key,
        flag=p.flag,
        raw_value=p.raw_value,
        canonical_value=p.canonical,
        evidence_page_no=ev.page_no if ev else None,
        evidence_bbox=ev.bbox if ev else None,
        evidence_text=ev.text if ev else None,
        mode=task.mode,
        guideline_version=task.guideline_version,
        normalization_version=NORMALIZATION_VERSION,
        rationale=rationale,
        comment=p.comment,
        supersedes_id=supersedes.id if supersedes else None,
        submitted=submitted,
    )


def annotator_heads(
    db: Session, task_id: uuid.UUID, document_id: uuid.UUID, annotator: str, role: str
) -> dict[UnitKey, AnnotationLabel]:
    heads: dict[UnitKey, AnnotationLabel] = {}
    for lab in db.scalars(
        select(AnnotationLabel)
        .where(
            AnnotationLabel.task_id == task_id,
            AnnotationLabel.document_id == document_id,
            AnnotationLabel.annotator == annotator,
            AnnotationLabel.role == role,
        )
        .order_by(AnnotationLabel.seq)
    ):
        heads[(lab.field_name, lab.line_key)] = lab
    return heads


def _head_to_prepared(lab: AnnotationLabel) -> _Prepared:
    ev = None
    if lab.evidence_page_no is not None:
        ev = dto.Evidence(
            page_no=lab.evidence_page_no,
            bbox=list(lab.evidence_bbox) if lab.evidence_bbox else None,
            text=lab.evidence_text,
        )
    return _Prepared(
        lab.field_name, lab.line_key, lab.flag, lab.raw_value, lab.canonical_value, ev, lab.comment
    )


def _missing_for_submit(task: AnnotationTask, effective: set[UnitKey]) -> list[str]:
    if task.schema == CONTRACT_V1:
        return [f for f in field_names(CONTRACT_V1) if (f, "") not in effective]
    lines = sorted({lk for _, lk in effective})
    if not lines:
        return ["<no lines labelled>"]
    return [f"{f}/{lk}" for lk in lines for f in BOQ_LABEL_FIELDS if (f, lk) not in effective]


def save_labels(
    db: Session, task: AnnotationTask, document_id: uuid.UUID, body: dto.LabelsSubmit
) -> dto.LabelsSaved:
    _lock_task_document(db, task, document_id)
    td, document = get_task_document(db, task, document_id)
    require_assignment(db, task, document_id, body.annotator, body.role)
    # Draft saves validate too: any invalid label rejects the WHOLE request (nothing is saved)
    # and the response lists every offending label, so the UI can mark them all at once.
    prepared: dict[UnitKey, _Prepared] = {}
    errors: list[LabelError] = []
    for li in body.labels:
        try:
            p = _prepare(task, td, document, li)
        except LabelError as exc:
            errors.append(exc)
            continue
        key = (p.field_name, p.line_key)
        if key in prepared:
            errors.append(
                LabelError(p.field_name, p.line_key, "duplicate-unit", "duplicate unit in request")
            )
            continue
        prepared[key] = p
    if errors:
        raise _invalid_many(errors)
    heads = annotator_heads(db, task.id, document_id, body.annotator, body.role)
    # Submission belongs to the assignment history, not just its latest heads.
    # This also detects legacy drafts that superseded every submitted head.
    previously_submitted = bool(
        db.scalar(
            select(
                select(AnnotationLabel.id)
                .where(
                    AnnotationLabel.task_id == task.id,
                    AnnotationLabel.document_id == document_id,
                    AnnotationLabel.annotator == body.annotator,
                    AnnotationLabel.role == body.role,
                    AnnotationLabel.submitted.is_(True),
                )
                .exists()
            )
        )
    )
    if not body.submit and previously_submitted:
        if any(key not in heads or not _same_content(heads[key], p) for key, p in prepared.items()):
            raise ApiProblem(
                409,
                "assignment-already-submitted",
                "Assignment already submitted",
                detail=(
                    "Draft not saved; reload the submitted form. Corrections require submit=true."
                ),
            )
        return dto.LabelsSaved(saved=[], submitted=True)
    effective = {k: _head_to_prepared(h) for k, h in heads.items()}
    effective.update(prepared)
    if body.submit:
        missing = _missing_for_submit(task, set(effective))
        if missing:
            raise ApiProblem(
                422,
                "incomplete-submission",
                "Not every field is labelled",
                detail=f"{len(missing)} unit(s) missing",
                missing=missing[:MAX_MISSING_LISTED],
            )
    saved: list[AnnotationLabel] = []
    for key, p in effective.items():
        head = heads.get(key)
        if key in prepared:
            if head is not None and _same_content(head, p) and (head.submitted or not body.submit):
                continue
        else:  # untouched unit: only needs a submitted copy when finalising a draft
            if not (body.submit and head is not None and not head.submitted):
                continue
        saved.append(
            _new_label(
                task,
                document_id,
                body.annotator,
                body.role,
                p,
                submitted=body.submit,
                supersedes=head,
            )
        )
    db.add_all(saved)
    db.commit()
    submitted = body.submit or previously_submitted
    return dto.LabelsSaved(saved=[label_out(s) for s in saved], submitted=submitted)


# --- adjudication, disputes, agreement ---------------------------------------------------


def disputes(state: TaskState) -> list[dto.DisputeOut]:
    out: list[dto.DisputeOut] = []
    for did, ds in state.docs.items():
        for (f, lk), u in ds.units.items():
            if u.resolution.status == DISPUTED:
                out.append(
                    dto.DisputeOut(
                        unit=dto.UnitRef(document_id=did, field_name=f, line_key=lk),
                        a=label_out(u.a) if u.a else None,
                        b=label_out(u.b) if u.b else None,
                    )
                )
    return out


def adjudicate(db: Session, task: AnnotationTask, body: dto.AdjudicationCreate) -> dto.LabelOut:
    _lock_task_document(db, task, body.unit.document_id)
    td, document = get_task_document(db, task, body.unit.document_id)
    state = load_state(db, task)
    ds = state.docs[document.id]
    if body.annotator in {a.annotator for a in ds.assignments}:
        raise ApiProblem(
            409, "adjudicator-conflict", "The adjudicator cannot be an annotator of this document"
        )
    key = (body.unit.field_name, body.unit.line_key)
    unit = ds.units.get(key)
    current_basis = dto.AdjudicationBasis(
        a_id=unit.a.id if unit and unit.a else None,
        b_id=unit.b.id if unit and unit.b else None,
        adjudication_id=unit.adjudication.id if unit and unit.adjudication else None,
    )
    if body.expected_basis != current_basis:
        raise ApiProblem(
            409,
            "adjudication-basis-changed",
            "The reviewed annotation labels have changed",
            detail="Refresh the labels and explicitly review the new basis before adjudicating",
        )
    allowed: tuple[str, ...] = (DISPUTED, "adjudicated")
    if ds.single:  # an adjudicator may override the single annotator's label
        allowed = (*allowed, RESOLVED_SINGLE, EXCLUDED)
    if unit is None or unit.resolution.status not in allowed:
        raise ApiProblem(
            409,
            "unit-not-disputed",
            "Only disputed units (or earlier adjudications) can be adjudicated",
        )
    try:
        p = _prepare(
            task,
            td,
            document,
            dto.LabelIn(
                field_name=key[0],
                line_key=key[1],
                flag=body.flag,
                raw_value=body.raw_value,
                evidence=body.evidence,
                comment=body.comment,
            ),
        )
    except LabelError as exc:
        raise _invalid_many([exc]) from exc
    row = _new_label(
        task,
        document.id,
        body.annotator,
        "adjudicator",
        p,
        submitted=True,
        supersedes=unit.adjudication,
        rationale=body.rationale,
    )
    db.add(row)
    db.commit()
    return label_out(row)


def _category(lab: AnnotationLabel, field_name: str) -> str:
    if lab.flag == FLAG_VALUE and field_name in CATEGORICAL_FIELDS:
        return f"value:{lab.canonical_value}"
    return lab.flag


def agreement(state: TaskState) -> dto.AgreementOut:
    if is_single(state.task):
        return dto.AgreementOut(applicable=False, reason="single_annotator")
    n: dict[str, int] = defaultdict(int)
    agreed: dict[str, int] = defaultdict(int)
    cats: dict[str, tuple[list[str], list[str]]] = defaultdict(lambda: ([], []))
    decision: tuple[list[str], list[str]] = ([], [])
    docs_both = 0
    for ds in state.docs.values():
        if not (ds.submitted["A"] and ds.submitted["B"]):
            continue
        docs_both += 1
        for (f, _lk), u in ds.units.items():
            if u.a is None or u.b is None:
                continue
            n[f] += 1
            same = (
                LabelView(u.a.flag, u.a.canonical_value).signature
                == LabelView(u.b.flag, u.b.canonical_value).signature
            )
            agreed[f] += int(same)
            decision[0].append(u.a.flag)
            decision[1].append(u.b.flag)
            if f in CATEGORICAL_FIELDS:
                cats[f][0].append(_category(u.a, f))
                cats[f][1].append(_category(u.b, f))
    names = [x.name for x in fields_for(state.task.schema) if x.scored]
    rows = [
        dto.FieldAgreementOut(
            field_name=f,
            n=n[f],
            agreed=agreed[f],
            percent=agreed[f] / n[f] if n[f] else None,
            kappa=cohen_kappa(*cats[f]) if f in cats else None,
        )
        for f in names
    ]
    rows.append(
        dto.FieldAgreementOut(
            field_name=NOT_PRESENT_DECISION,
            n=len(decision[0]),
            agreed=sum(x == y for x, y in zip(*decision, strict=True)),
            percent=(
                sum(x == y for x, y in zip(*decision, strict=True)) / len(decision[0])
                if decision[0]
                else None
            ),
            kappa=cohen_kappa(*decision),
        )
    )
    return dto.AgreementOut(docs_with_both=docs_both, fields=rows)


def list_tasks(db: Session, project_id: uuid.UUID | None) -> list[dto.TaskOut]:
    stmt = select(AnnotationTask).order_by(
        AnnotationTask.created_at.desc(), AnnotationTask.id.desc()
    )
    if project_id is not None:
        stmt = stmt.where(AnnotationTask.project_id == project_id)
    return [task_out(load_state(db, t)) for t in db.scalars(stmt)]


def is_resolved(res: Resolution) -> bool:
    return res.status in RESOLVED_STATUSES


def is_excluded(res: Resolution) -> bool:
    return res.status == EXCLUDED
