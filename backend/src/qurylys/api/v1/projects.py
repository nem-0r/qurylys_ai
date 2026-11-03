import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from qurylys.api.errors import ApiProblem
from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.api.schemas import Page, ProjectCreate, ProjectOut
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
    db.commit()
    db.refresh(project)
    response.headers["Location"] = f"/api/v1/projects/{project.id}"
    return _out(project, 0)


@router.get("/projects", response_model=Page[ProjectOut])
def list_projects(db: Db, limit: Limit = 50, cursor: Cursor = None) -> Page[ProjectOut]:
    rows, nxt = paginate(db, select(Project), Project.created_at, Project.id, limit, cursor)
    counts = _counts(db, [p.id for p in rows])
    return Page(items=[_out(p, counts.get(p.id, 0)) for p in rows], next_cursor=nxt)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, db: Db) -> ProjectOut:
    project = get_project_or_404(db, project_id)
    return _out(project, _counts(db, [project.id]).get(project.id, 0))
