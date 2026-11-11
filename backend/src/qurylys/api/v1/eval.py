"""Product annotation & evaluation API (/api/v1/eval): label documents, resolve gold, measure
real accuracy. Separate from research gold. Errors are problem+json."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse

from qurylys.annotation import dto, forms, language, scoring, service
from qurylys.api.deps import get_storage
from qurylys.api.errors import ApiProblem
from qurylys.api.v1.projects import Db
from qurylys.db.models import Document
from qurylys.storage import Storage

Store = Annotated[Storage, Depends(get_storage)]


def page_text_loader(storage: Storage) -> language.PageTextLoader:
    """Re-extract page text from the stored original (page text is not persisted); used only
    to classify evidence-page language when scoring."""

    def load(document: Document, ocr: bool) -> dict[int, str]:
        from qurylys.retrieval.indexing import default_text_source

        source = default_text_source(storage.local_path("originals", document.storage_key), ocr)
        return dict(source.pages)

    return load


router = APIRouter(prefix="/eval", tags=["eval"])


@router.post("/tasks", status_code=201, response_model=dto.TaskOut, response_model_by_alias=True)
def create_task(body: dto.TaskCreate, response: Response, db: Db) -> dto.TaskOut:
    """Create a labelling task over a frozen document set. For `boq_v1` the K sampled pages per
    document are drawn deterministically (seed = task id + document id) and stored now."""
    task = service.create_task(db, body)
    response.headers["Location"] = f"/api/v1/eval/tasks/{task.id}"
    return service.task_out(service.load_state(db, task))


@router.get("/tasks", response_model=list[dto.TaskOut], response_model_by_alias=True)
def list_tasks(db: Db, project_id: uuid.UUID | None = None) -> list[dto.TaskOut]:
    """Tasks (newest first) with progress counters, optionally for one project."""
    return service.list_tasks(db, project_id)


@router.get("/tasks/{task_id}", response_model=dto.TaskDetail, response_model_by_alias=True)
def get_task(task_id: uuid.UUID, db: Db) -> dto.TaskDetail:
    """Task with its documents, assignments and per-document status."""
    return service.task_detail(service.load_state(db, service.get_task(db, task_id)))


@router.post("/tasks/{task_id}/assignments", status_code=201, response_model=dto.AssignmentOut)
def add_assignment(task_id: uuid.UUID, body: dto.AssignmentCreate, db: Db) -> dto.AssignmentOut:
    """Assign an annotator (free-text name) as role A or B on one document. One annotator per
    role per document; the same name cannot hold both roles. Single-annotator tasks reject B
    (422 single-annotator-task)."""
    row = service.add_assignment(db, service.get_task(db, task_id), body)
    return dto.AssignmentOut(
        id=row.id,
        document_id=row.document_id,
        annotator=row.annotator,
        role=row.role,
        submitted=False,
        created_at=row.created_at,
    )


@router.get(
    "/tasks/{task_id}/documents/{document_id}/form",
    response_model=dto.FormOut,
    response_model_by_alias=True,
)
def get_form(
    task_id: uuid.UUID, document_id: uuid.UUID, annotator: str, role: str, db: Db
) -> dto.FormOut:
    """Annotation form: schema fields, sampled pages (BoQ) and this annotator's latest labels.
    System-extracted values appear in `system` ONLY for assisted tasks; blind tasks never read
    extraction results here."""
    if role not in ("A", "B"):
        raise ApiProblem(422, "invalid-role", "role must be A or B")
    return forms.build_form(db, service.get_task(db, task_id), document_id, annotator, role)


@router.post(
    "/tasks/{task_id}/documents/{document_id}/labels",
    status_code=201,
    response_model=dto.LabelsSaved,
)
def save_labels(
    task_id: uuid.UUID, document_id: uuid.UUID, body: dto.LabelsSubmit, db: Db
) -> dto.LabelsSaved:
    """Append labels (draft, or final when `submit` is true). Rows are never updated: a changed
    value adds a row that supersedes the previous one. Final submit needs every contract field
    (or, for BoQ, all 7 fields of each labelled line) to be labelled."""
    return service.save_labels(db, service.get_task(db, task_id), document_id, body)


@router.get("/tasks/{task_id}/disputes", response_model=list[dto.DisputeOut])
def get_disputes(task_id: uuid.UUID, db: Db) -> list[dto.DisputeOut]:
    """Units where A and B disagree (or only one labelled it) and nobody adjudicated yet."""
    return service.disputes(service.load_state(db, service.get_task(db, task_id)))


@router.post("/tasks/{task_id}/adjudications", status_code=201, response_model=dto.LabelOut)
def adjudicate(task_id: uuid.UUID, body: dto.AdjudicationCreate, db: Db) -> dto.LabelOut:
    """Resolve a disputed unit. Appends an `adjudicator` label with a mandatory rationale; the
    adjudicator must not be an A/B annotator of that document."""
    return service.adjudicate(db, service.get_task(db, task_id), body)


@router.get("/tasks/{task_id}/agreement", response_model=dto.AgreementOut)
def get_agreement(task_id: uuid.UUID, db: Db) -> dto.AgreementOut:
    """Per-field percent agreement of A vs B (submitted labels) and Cohen's kappa for
    categorical fields (currency, unit) and for the value/not_present/ambiguous decision.
    Single-annotator tasks return `{"applicable": false, "reason": "single_annotator"}`."""
    return service.agreement(service.load_state(db, service.get_task(db, task_id)))


@router.post(
    "/tasks/{task_id}/score",
    status_code=201,
    response_model=dto.ScoreRunOut,
    response_model_by_alias=True,
)
def score(
    task_id: uuid.UUID, db: Db, storage: Store, body: dto.ScoreRequest | None = None
) -> dto.ScoreRunOut:
    """Score resolved gold against the latest extraction run of every document and store an
    append-only ScoreRun. Only resolved gold counts; disputed/ambiguous/pending units are
    counted separately. Assisted tasks are flagged as biased."""
    row = scoring.score_task(
        db,
        service.get_task(db, task_id),
        body.method_filter if body is not None else None,
        page_text_loader(storage),
    )
    return scoring.score_run_out(row)


@router.get(
    "/tasks/{task_id}/scores", response_model=list[dto.ScoreRunOut], response_model_by_alias=True
)
def list_scores(task_id: uuid.UUID, db: Db) -> list[dto.ScoreRunOut]:
    """Stored ScoreRuns of the task, newest first."""
    service.get_task(db, task_id)
    return scoring.list_scores(db, task_id)


@router.get("/tasks/{task_id}/export", response_class=StreamingResponse)
def export(task_id: uuid.UUID, db: Db, storage: Store) -> StreamingResponse:
    """JSONL (application/x-ndjson): meta line, resolved gold units, scored errors. Contains
    labelled document values: for local analysis only, never commit."""
    service.get_task(db, task_id)
    return StreamingResponse(
        scoring.export_lines(db, task_id, page_text_loader(storage)),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": f'attachment; filename="annotation-{task_id}.jsonl"'},
    )
