"""Finding #6: an uncertain COMMIT outcome must never delete a stored original."""

from __future__ import annotations

import io
import uuid
from typing import Any

import pytest
from conftest import RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import blobs

from qurylys.db.models import Document
from qurylys.documents import service
from qurylys.documents.service import upload_document
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def _upload(
    s: Session, storage: LocalStorage, enq: RecordingEnqueuer, project_id: uuid.UUID, data: bytes
) -> dict[str, Any]:
    return upload_document(
        s,
        storage,
        enq,
        project_id=project_id,
        file=io.BytesIO(data),
        filename="a.pdf",
        doc_type=None,
        idempotency_key=None,
        max_bytes=10_000_000,
    )


def _lost_ack(s: Session, *, really_commit: bool) -> None:
    """Make `s.commit()` raise the way a dropped connection does, with or without a COMMIT."""
    real_commit = s.commit

    def commit() -> None:
        if really_commit:
            real_commit()
        else:
            s.rollback()
        raise OperationalError("COMMIT", {}, Exception("server closed the connection"))

    s.commit = commit  # type: ignore[method-assign]


def _docs(sf: sessionmaker[Session]) -> int:
    with sf() as s:
        return int(s.scalar(select(func.count()).select_from(Document)) or 0)


def test_commit_applied_but_ack_lost_keeps_the_original_and_succeeds(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    enqueuer: RecordingEnqueuer,
) -> None:
    with session_factory() as s:
        _lost_ack(s, really_commit=True)
        body = _upload(s, storage, enqueuer, uuid.UUID(project_id), make_pdf("acked"))
    assert _docs(session_factory) == 1
    assert len(blobs(storage)) == 1  # the committed row still has its original
    assert enqueuer.calls == [uuid.UUID(body["job_id"])]  # and the job is published


def test_commit_that_did_not_happen_removes_the_blob(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    enqueuer: RecordingEnqueuer,
) -> None:
    with session_factory() as s:
        _lost_ack(s, really_commit=False)
        with pytest.raises(OperationalError):
            _upload(s, storage, enqueuer, uuid.UUID(project_id), make_pdf("lost"))
    assert _docs(session_factory) == 0
    assert blobs(storage) == []  # DB confirmed there is no row: orphan removed
    assert enqueuer.calls == []


def test_unverifiable_outcome_keeps_the_blob(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    enqueuer: RecordingEnqueuer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def down(*_a: Any, **_k: Any) -> bool:
        raise OperationalError("SELECT", {}, Exception("still down"))

    monkeypatch.setattr(service, "_document_row_exists", down)
    with session_factory() as s:
        _lost_ack(s, really_commit=True)
        with pytest.raises(OperationalError):
            _upload(s, storage, enqueuer, uuid.UUID(project_id), make_pdf("unknown"))
    assert _docs(session_factory) == 1
    assert len(blobs(storage)) == 1  # never deleted on an uncertain outcome
