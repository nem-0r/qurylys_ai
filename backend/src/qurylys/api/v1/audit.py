"""Read the project ledger with bounded keyset pagination under global API authentication."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from qurylys.api.pagination import Cursor, Limit, paginate
from qurylys.api.schemas import Page
from qurylys.api.v1.projects import Db, get_project_or_404
from qurylys.db.audit_models import AuditEvent

router = APIRouter(tags=["audit"])


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID | None
    job_id: uuid.UUID | None
    event_type: str
    actor: str
    payload: dict[str, Any]
    created_at: datetime


@router.get("/projects/{project_id}/audit-events", response_model=Page[AuditEventOut])
def list_audit_events(
    project_id: uuid.UUID, db: Db, limit: Limit = 50, cursor: Cursor = None
) -> Page[AuditEventOut]:
    get_project_or_404(db, project_id)
    events, nxt = paginate(
        db,
        select(AuditEvent).where(AuditEvent.project_id == project_id),
        AuditEvent.created_at,
        AuditEvent.id,
        limit,
        cursor,
    )
    return Page(items=[AuditEventOut.model_validate(event) for event in events], next_cursor=nxt)
