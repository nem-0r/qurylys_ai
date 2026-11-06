"""Project-fenced user-defined package inventories and append-only review."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from qurylys.api.deps import get_storage
from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.db.package_models import PackageRun, PackageTemplate
from qurylys.db.session import get_db
from qurylys.packages import service
from qurylys.packages.schemas import DecisionInput, RunInput, TemplateInput
from qurylys.storage import Storage

router = APIRouter(tags=["packages"])
Db = Annotated[Session, Depends(get_db)]
Store = Annotated[Storage, Depends(get_storage)]


@router.get("/projects/{project_id}/package-templates")
def templates(
    project_id: uuid.UUID, db: Db, limit: Limit = 50, cursor: Cursor = None
) -> dict[str, Any]:
    service.project(db, project_id)
    rows, nxt = paginate(
        db,
        select(PackageTemplate).where(PackageTemplate.project_id == project_id),
        PackageTemplate.created_at,
        PackageTemplate.id,
        limit,
        cursor,
    )
    return {"items": [service.template_out(row) for row in rows], "next_cursor": nxt}


@router.post("/projects/{project_id}/package-templates", status_code=201)
def create_template(project_id: uuid.UUID, body: TemplateInput, db: Db) -> dict[str, Any]:
    return service.template_out(service.create_template(db, project_id, body))


@router.post("/projects/{project_id}/package-templates/{template_id}/versions", status_code=201)
def version(
    project_id: uuid.UUID, template_id: uuid.UUID, body: TemplateInput, db: Db
) -> dict[str, Any]:
    return service.template_out(service.create_template(db, project_id, body, template_id))


@router.get("/projects/{project_id}/package-runs")
def runs(project_id: uuid.UUID, db: Db, limit: Limit = 50, cursor: Cursor = None) -> dict[str, Any]:
    service.project(db, project_id)
    rows, nxt = paginate(
        db,
        select(PackageRun).where(PackageRun.project_id == project_id),
        PackageRun.created_at,
        PackageRun.id,
        limit,
        cursor,
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "status": row.status,
                "template_id": str(row.template_id) if row.template_id else None,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
        "next_cursor": nxt,
    }


@router.post("/projects/{project_id}/package-runs", status_code=201)
def create_run(project_id: uuid.UUID, body: RunInput, db: Db, storage: Store) -> dict[str, Any]:
    return service.view(db, service.create_run(db, project_id, body.template_id, storage))


@router.get("/projects/{project_id}/package-runs/{run_id}")
def get_run(project_id: uuid.UUID, run_id: uuid.UUID, db: Db) -> dict[str, Any]:
    return service.view(db, service.run(db, project_id, run_id))


@router.post(
    "/projects/{project_id}/package-runs/{run_id}/rows/{row_id}/decisions", status_code=201
)
def decide(
    project_id: uuid.UUID, run_id: uuid.UUID, row_id: uuid.UUID, body: DecisionInput, db: Db
) -> dict[str, Any]:
    return service.decide(db, project_id, run_id, row_id, body)
