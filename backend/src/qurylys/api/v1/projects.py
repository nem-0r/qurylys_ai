import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.api.schemas import Page, ProjectCreate, ProjectOut, ProjectPatch
from qurylys.db.audit import append_event
from qurylys.db.models import Document, Project
from qurylys.db.session import get_db

router = APIRouter(tags=["projects"])
Db = Annotated[Session, Depends(get_db)]


def _out(project: Project, count: int) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        description=project.description,
        allow_hosted_llm=project.allow_hosted_llm,
        document_count=count,
        created_at=project.created_at,
        archived_at=project.archived_at,
    )


def _counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = db.execute(
        select(Document.project_id, func.count())
        .where(Document.project_id.in_(ids))
        .group_by(Document.project_id)
    )
    return {pid: n for pid, n in rows}


def get_project_or_404(db: Session, project_id: uuid.UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise ApiProblem(404, "not-found", "Project not found")
    return project


@router.post("/projects", status_code=201, response_model=ProjectOut)
def create_project(body: ProjectCreate, response: Response, db: Db) -> ProjectOut:
    project = Project(
        name=body.name, description=body.description, allow_hosted_llm=body.allow_hosted_llm
    )
    db.add(project)
    db.flush()
    append_event(
        db,
        project_id=project.id,
        event_type="project.created",
        payload={"hosted_llm_allowed": project.allow_hosted_llm},
    )
    db.commit()
    db.refresh(project)
    response.headers["Location"] = f"/api/v1/projects/{project.id}"
    return _out(project, 0)


@router.get("/projects", response_model=Page[ProjectOut])
def list_projects(
    db: Db,
    limit: Limit = 50,
    cursor: Cursor = None,
    archived: Literal["active", "archived", "all"] = "active",
) -> Page[ProjectOut]:
    """Archive is visibility only: get/data/history remain available for archived projects.

    The filter applies before keyset pagination and document counts include all documents.
    """
    query = select(Project)
    if archived == "active":
        query = query.where(Project.archived_at.is_(None))
    elif archived == "archived":
        query = query.where(Project.archived_at.is_not(None))
    rows, nxt = paginate(db, query, Project.created_at, Project.id, limit, cursor)
    counts = _counts(db, [p.id for p in rows])
    return Page(items=[_out(p, counts.get(p.id, 0)) for p in rows], next_cursor=nxt)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, db: Db) -> ProjectOut:
    project = get_project_or_404(db, project_id)
    return _out(project, _counts(db, [project.id]).get(project.id, 0))


def _locked_project(db: Session, project_id: uuid.UUID) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise ApiProblem(404, "not-found", "Project not found")
    return project


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: uuid.UUID, body: ProjectPatch, db: Db) -> ProjectOut:
    project = _locked_project(db, project_id)
    changed = []
    for field in sorted(body.model_fields_set):
        value = getattr(body, field)
        if getattr(project, field) != value:
            setattr(project, field, value)
            changed.append(field)
    if changed:
        append_event(
            db,
            project_id=project.id,
            event_type="project.settings_changed",
            payload={"changed_fields": changed},
        )
    db.commit()
    return _out(project, _counts(db, [project.id]).get(project.id, 0))


def _archive(project_id: uuid.UUID, db: Session, archived: bool) -> ProjectOut:
    project = _locked_project(db, project_id)
    if (project.archived_at is not None) != archived:
        project.archived_at = datetime.now(UTC) if archived else None
        append_event(
            db, project_id=project.id, event_type="project.archived", payload={"archived": archived}
        )
    db.commit()
    return _out(project, _counts(db, [project.id]).get(project.id, 0))


@router.post("/projects/{project_id}/archive", response_model=ProjectOut)
def archive_project(project_id: uuid.UUID, db: Db) -> ProjectOut:
    return _archive(project_id, db, True)


@router.post("/projects/{project_id}/restore", response_model=ProjectOut)
def restore_project(project_id: uuid.UUID, db: Db) -> ProjectOut:
    return _archive(project_id, db, False)
