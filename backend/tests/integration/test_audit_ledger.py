"""Atomic, private append-only business records against actual PostgreSQL triggers."""

import json
import uuid

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from stubs import FlakyRunner, StubRunner, sample_output
from test_api_projects_documents import upload

from qurylys.db.audit import append_event
from qurylys.db.audit_models import AuditEvent
from qurylys.db.models import JobAttempt, ProcessingJob, Project
from qurylys.documents import service as uploads
from qurylys.jobs.service import Outcome, _persist_results, claim_job, run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def events(sf: sessionmaker[Session], project_id: str) -> list[AuditEvent]:
    with sf() as session:
        return list(
            session.scalars(
                select(AuditEvent).where(AuditEvent.project_id == uuid.UUID(project_id))
            )
        )


def test_project_upload_replay_and_rejection_are_private(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    data = make_pdf("PRIVATE DOCUMENT CONTENT")
    headers = {"Idempotency-Key": "audit-replay"}
    first = upload(client, project_id, data, "SECRET_FILENAME.pdf", headers=headers)
    assert first.status_code == 202
    assert (
        upload(client, project_id, data, "SECRET_FILENAME.pdf", headers=headers).status_code == 202
    )
    assert upload(client, project_id, data).status_code == 409
    assert upload(client, project_id, b"PRIVATE BAD FILE", "SECRET_FILENAME.pdf").status_code == 415
    rows = events(session_factory, project_id)
    assert [r.event_type for r in rows].count("project.created") == 1
    assert [r.event_type for r in rows].count("document.uploaded") == 1
    assert {r.payload["reason"] for r in rows if r.event_type == "document.upload_rejected"} == {
        "duplicate",
        "unsupported_format",
    }
    serialized = json.dumps([r.payload for r in rows])
    assert "PRIVATE" not in serialized and "SECRET" not in serialized
    assert all(r.actor == "local" for r in rows)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_event SET actor='local'",
        "DELETE FROM audit_event",
        "TRUNCATE audit_event",
    ],
)
def test_database_rejects_ledger_mutation(
    statement: str, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        with pytest.raises(DBAPIError, match="append-only"):
            session.execute(text(statement))
        session.rollback()
    assert len(events(session_factory, project_id)) == 1


def test_audit_rollback_and_payload_allowlist(
    project_id: str, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        append_event(
            session,
            project_id=uuid.UUID(project_id),
            event_type="document.upload_rejected",
            payload={"reason": "too_large"},
        )
        session.flush()
        session.rollback()
        with pytest.raises(ValueError):
            append_event(
                session,
                project_id=uuid.UUID(project_id),
                event_type="document.upload_rejected",
                payload={"reason": "PRIVATE RAW ERROR"},
            )
        with pytest.raises(ValueError):
            append_event(
                session,
                project_id=uuid.UUID(project_id),
                event_type="document.uploaded",
                payload={"filename": "PRIVATE"},
            )
    assert len(events(session_factory, project_id)) == 1


def test_upload_audit_failure_rolls_back_acceptance(
    client: TestClient,
    project_id: str,
    monkeypatch: pytest.MonkeyPatch,
    session_factory: sessionmaker[Session],
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("audit failure")

    monkeypatch.setattr(uploads, "append_event", fail)
    with pytest.raises(RuntimeError, match="audit failure"):
        upload(client, project_id, make_pdf("atomic acceptance"))
    assert len(events(session_factory, project_id)) == 1
    with session_factory() as session:
        assert session.scalar(select(ProcessingJob)) is None


def test_failed_rejection_audit_preserves_original_problem(
    client: TestClient, project_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("PRIVATE DB FAILURE")

    monkeypatch.setattr(uploads, "append_event", fail)
    monkeypatch.setattr(uploads.log, "warning", fail)
    response = upload(client, project_id, b"not pdf")
    assert response.status_code == 415 and "PRIVATE" not in response.text


def test_job_terminal_event_atomic_and_redelivery_safe(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    body = upload(client, project_id, make_pdf("terminal")).json()
    job_id = uuid.UUID(body["job_id"])
    with session_factory() as session:
        attempt = claim_job(session, job_id)
        assert attempt is not None
        _persist_results(session, session.get_one(ProcessingJob, job_id), attempt, sample_output())
        session.rollback()
    assert not [r for r in events(session_factory, project_id) if r.event_type == "job.finished"]
    # The rolled-back persistence must leave the claim live; exercise actual finish atomically.
    with session_factory() as session:
        job = session.get_one(ProcessingJob, job_id)
        attempt = session.scalar(select(JobAttempt).where(JobAttempt.job_id == job_id))
        assert attempt is not None
        _persist_results(
            session, job, attempt, sample_output(stage_errors={"ocr": "PRIVATE PROVIDER ERROR"})
        )
        session.commit()
    result = run_job(job_id, session_factory=session_factory, storage=storage, runner=StubRunner())
    assert result == Outcome.SKIPPED
    rows = [r for r in events(session_factory, project_id) if r.event_type == "job.finished"]
    assert len(rows) == 1 and rows[0].payload["status"] == "PARTIALLY_COMPLETED"
    assert rows[0].payload["stages"]["ocr"] == "failed"
    assert "PRIVATE" not in json.dumps(rows[0].payload)


def test_failed_job_and_queued_cancel_have_one_terminal_record(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    first = upload(client, project_id, make_pdf("fail")).json()
    result = run_job(
        uuid.UUID(first["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=FlakyRunner(1),
        max_attempts=1,
    )
    assert result == Outcome.FAILED
    second = upload(client, project_id, make_pdf("cancel")).json()
    assert client.post(f"/api/v1/jobs/{second['job_id']}/cancel").status_code == 200
    terminal = [r for r in events(session_factory, project_id) if r.event_type == "job.finished"]
    assert {r.payload["status"] for r in terminal} == {"FAILED", "CANCELLED"}
    assert len(terminal) == 2


def test_project_creation_audit_failure_is_atomic(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, session_factory: sessionmaker[Session]
) -> None:
    from qurylys.api.v1 import projects

    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("audit failure")

    monkeypatch.setattr(projects, "append_event", fail)
    with pytest.raises(RuntimeError, match="audit failure"):
        client.post("/api/v1/projects", json={"name": "must rollback"})
    with session_factory() as session:
        assert session.scalar(select(Project)) is None
        assert session.scalar(select(AuditEvent)) is None


def test_review_events_exclude_values_comments_and_replay(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    body = upload(client, project_id, make_pdf("review audit")).json()
    run_job(
        uuid.UUID(body["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(),
    )
    fields = client.get(f"/api/v1/documents/{body['document_id']}/fields").json()["fields"]
    field = next(row for row in fields if row["field_name"] == "contract_number")
    route = f"/api/v1/documents/{body['document_id']}/fields/{field['id']}/reviews"
    corrected = client.post(
        route,
        json={
            "action": "correct",
            "expected_seq": 0,
            "value": "PRIVATE_VALUE",
            "reason_code": "other",
            "comment": "PRIVATE_COMMENT",
        },
    )
    assert corrected.status_code == 201, corrected.text
    assert client.post(route, json={"action": "approve", "expected_seq": 1}).status_code == 201
    assert client.post(route, json={"action": "approve", "expected_seq": 2}).status_code == 200
    rows = [r for r in events(session_factory, project_id) if r.event_type == "field.reviewed"]
    assert len(rows) == 2
    assert {row.payload["action"] for row in rows} == {"correct", "approve"}
    assert "PRIVATE" not in json.dumps([row.payload for row in rows])


def test_audit_api_is_bounded_paginated_and_project_scoped(
    client: TestClient,
    project_id: str,
) -> None:
    upload(client, project_id, b"bad")
    other = client.post("/api/v1/projects", json={"name": "other"}).json()["id"]
    route = f"/api/v1/projects/{project_id}/audit-events"
    first = client.get(f"{route}?limit=1")
    assert first.status_code == 200
    body = first.json()
    assert len(body["items"]) == 1 and body["next_cursor"]
    second = client.get(f"{route}?limit=1&cursor={body['next_cursor']}").json()
    rows = body["items"] + second["items"]
    assert len({row["id"] for row in rows}) == 2
    assert all(row["project_id"] == project_id and row["project_id"] != other for row in rows)
    assert all("dedupe_key" not in row for row in rows)
    assert second["next_cursor"] is None
    assert client.get(f"{route}?limit=201").status_code == 422
    assert client.get(f"{route}?cursor=bad").status_code == 400
    assert client.get(f"/api/v1/projects/{uuid.uuid4()}/audit-events").status_code == 404


def test_repeated_rejected_uploads_create_bounded_audit_rows(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    for _ in range(12):
        assert upload(client, project_id, b"PRIVATE BAD FILE", "a.pdf").status_code == 415
    rejected = [
        r for r in events(session_factory, project_id) if r.event_type == "document.upload_rejected"
    ]
    # One row per (project, reason, minute bucket); a minute boundary may split it in two.
    assert 1 <= len(rejected) <= 2
    assert {r.payload["reason"] for r in rejected} == {"unsupported_format"}


def test_rejection_audit_buckets_by_project_reason_and_minute(
    project_id: str, session_factory: sessionmaker[Session]
) -> None:
    from datetime import UTC, datetime

    from qurylys.db.audit import record_upload_rejected

    pid = uuid.UUID(project_id)
    t0 = datetime(2026, 11, 6, 10, 0, 5, tzinfo=UTC)
    t1 = datetime(2026, 11, 6, 10, 0, 55, tzinfo=UTC)
    t2 = datetime(2026, 11, 6, 10, 1, 1, tzinfo=UTC)
    with session_factory.begin() as s:
        wrote = [
            record_upload_rejected(s, pid, "duplicate", now=t0),
            record_upload_rejected(s, pid, "duplicate", now=t1),  # same bucket: dropped
            record_upload_rejected(s, pid, "too_large", now=t1),  # other reason: kept
            record_upload_rejected(s, pid, "duplicate", now=t2),  # next minute: kept
        ]
    assert wrote == [True, False, True, True]
    assert len([r for r in events(session_factory, project_id) if r.dedupe_key]) == 3
