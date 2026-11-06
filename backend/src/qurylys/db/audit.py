"""Transaction-owned, content-free audit writes. This module never commits."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from qurylys.db.audit_models import AuditEvent
from qurylys.db.ids import new_id
from qurylys.db.models import Document, ProcessingJob

_FIELDS = {
    "project.created": {"hosted_llm_allowed"},
    "project.settings_changed": {"changed_fields"},
    "project.archived": {"archived"},
    "document.uploaded": {"sha256", "size_bytes", "doc_type", "page_count"},
    "document.upload_rejected": {"reason"},
    "field.reviewed": {"review_id", "field_id", "action"},
    "job.finished": {"status", "attempt_no", "stages"},
}
_REASONS = {
    "unsupported_format",
    "corrupt_pdf",
    "too_large",
    "storage",
    "duplicate",
    "quota",
    "invalid_request",
    "idempotency_conflict",
    "unavailable",
    "internal",
}


def append_event(
    session: Session,
    *,
    project_id: uuid.UUID,
    event_type: str,
    payload: dict[str, Any],
    document_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    actor: str = "local",
    dedupe_key: str | None = None,
) -> AuditEvent:
    if actor != "local" or event_type not in _FIELDS or set(payload) - _FIELDS[event_type]:
        raise ValueError("Unsupported audit event")
    if event_type == "document.upload_rejected" and payload.get("reason") not in _REASONS:
        raise ValueError("Unsupported audit rejection classification")
    if event_type == "field.reviewed":
        uuid.UUID(payload["review_id"])
        uuid.UUID(payload["field_id"])
        if payload.get("action") not in {"approve", "correct", "reject"}:
            raise ValueError("Unsupported audit review action")
    if event_type == "project.settings_changed" and (
        not isinstance(payload.get("changed_fields"), list)
        or set(payload["changed_fields"])
        - {"name", "description", "allow_hosted_llm", "hosted_llm_allowed"}
    ):
        raise ValueError("Unsupported audit settings fields")
    if event_type in {"project.created", "project.archived"} and any(
        not isinstance(value, bool) for value in payload.values()
    ):
        raise ValueError("Audit project flags must be booleans")
    event = AuditEvent(
        project_id=project_id,
        document_id=document_id,
        job_id=job_id,
        event_type=event_type,
        actor=actor,
        payload=payload,
        dedupe_key=dedupe_key,
    )
    session.add(event)
    return event


def record_upload_rejected(
    session: Session, project_id: uuid.UUID, reason: str, *, now: datetime | None = None
) -> bool:
    """At most one audit row per (project, reason, minute); returns True if a row was written.

    The ledger is append-only (DB triggers), so repeats inside the bucket are dropped
    (`ON CONFLICT DO NOTHING` on `dedupe_key`) and only counted by the caller's metric
    `qurylys_upload_rejections_total`. Repeated rejected uploads therefore create a bounded
    number of rows: <= 10 reasons x 1 per minute per project.
    """
    if reason not in _REASONS:
        raise ValueError("Unsupported audit rejection classification")
    bucket = int((now or datetime.now(UTC)).timestamp() // 60)
    result = session.execute(
        insert(AuditEvent)
        .values(
            id=new_id(),
            project_id=project_id,
            event_type="document.upload_rejected",
            actor="local",
            payload={"reason": reason},
            dedupe_key=f"upload_rejected:{project_id}:{reason}:{bucket}",
        )
        .on_conflict_do_nothing(index_elements=[AuditEvent.dedupe_key])
        .returning(AuditEvent.id)
    )
    return result.first() is not None


def record_job_finished(
    session: Session,
    job: ProcessingJob,
    *,
    attempt_no: int | None = None,
    stages: dict[str, str] | None = None,
) -> None:
    if job.document_id is None:
        return
    project_id = session.scalar(select(Document.project_id).where(Document.id == job.document_id))
    if project_id is None:
        return
    # Conditional transitions fence writers; this key additionally makes redelivery harmless.
    session.execute(
        insert(AuditEvent)
        .values(
            id=new_id(),
            project_id=project_id,
            document_id=job.document_id,
            job_id=job.id,
            event_type="job.finished",
            actor="local",
            payload={"status": job.status, "attempt_no": attempt_no, "stages": stages or {}},
            dedupe_key=f"job.finished:{job.id}",
        )
        .on_conflict_do_nothing(index_elements=[AuditEvent.dedupe_key])
    )
