"""Findings #14 (idempotent concurrent upload), #9 (quotas), #7 (isolated inspect) on Postgres."""

import io
import threading
import uuid
from typing import Any

import pytest
from conftest import RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import blobs, upload

from qurylys.api.errors import ApiProblem
from qurylys.db.models import Document, IdempotencyRecord
from qurylys.documents import service
from qurylys.documents.service import upload_document
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def _up(
    sf: sessionmaker[Session],
    storage: LocalStorage,
    enq: RecordingEnqueuer,
    project_id: uuid.UUID,
    data: bytes,
    key: str | None,
) -> dict[str, Any]:
    with sf() as s:
        return upload_document(
            s,
            storage,
            enq,
            project_id=project_id,
            file=io.BytesIO(data),
            filename="a.pdf",
            doc_type=None,
            idempotency_key=key,
            max_bytes=10_000_000,
        )


@pytest.fixture
def pid(client: TestClient, project_id: str) -> uuid.UUID:
    return uuid.UUID(project_id)


def _gate_first_inspect(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Event, threading.Event]:
    """The first caller of _inspect_pdf blocks until released (after it holds the claim)."""
    entered, release = threading.Event(), threading.Event()
    real = service._inspect_pdf
    first = threading.Lock()
    took = [False]

    def gated(path: str) -> int:
        with first:
            mine = not took[0]
            took[0] = True
        if mine:
            entered.set()
            assert release.wait(15)
        return real(path)

    monkeypatch.setattr(service, "_inspect_pdf", gated)
    return entered, release


def test_concurrent_same_key_waits_then_replays_without_500(
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    pid: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, release = _gate_first_inspect(monkeypatch)
    enq = RecordingEnqueuer()
    data = make_pdf("idem")
    results: list[dict[str, Any]] = []
    t = threading.Thread(
        target=lambda: results.append(_up(session_factory, storage, enq, pid, data, "k1"))
    )
    t.start()
    assert entered.wait(10)
    second: list[dict[str, Any]] = []
    t2 = threading.Thread(
        target=lambda: second.append(_up(session_factory, storage, enq, pid, data, "k1"))
    )
    t2.start()
    t2.join(1.0)
    assert t2.is_alive(), "second request must wait for the winner"
    release.set()
    t.join(15)
    t2.join(15)
    assert len(results) == 1 and second == results  # identical replay body
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 1
        assert s.scalar(select(func.count()).select_from(IdempotencyRecord)) == 1
    assert len(blobs(storage)) == 1


def test_waiting_too_long_returns_409_in_progress(
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    pid: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service, "IDEMPOTENCY_WAIT_MS", 300)
    entered, release = _gate_first_inspect(monkeypatch)
    enq = RecordingEnqueuer()
    data = make_pdf("idem2")
    t = threading.Thread(target=lambda: _up(session_factory, storage, enq, pid, data, "k2"))
    t.start()
    assert entered.wait(10)
    with pytest.raises(ApiProblem) as ei:
        _up(session_factory, storage, enq, pid, data, "k2")
    assert ei.value.status == 409 and ei.value.slug == "idempotency-in-progress"
    release.set()
    t.join(15)
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 1


def test_concurrent_identical_files_different_keys_give_409_not_500(
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    pid: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, release = _gate_first_inspect(monkeypatch)
    enq = RecordingEnqueuer()
    data = make_pdf("race")
    errors: list[BaseException] = []

    def loser() -> None:
        try:
            _up(session_factory, storage, enq, pid, data, "kA")
        except BaseException as e:
            errors.append(e)

    t = threading.Thread(target=loser)
    t.start()
    assert entered.wait(10)
    _up(session_factory, storage, enq, pid, data, "kB")  # winner commits first
    release.set()
    t.join(15)
    assert len(errors) == 1
    assert isinstance(errors[0], ApiProblem) and errors[0].status == 409
    assert errors[0].slug == "duplicate-document"
    assert len(blobs(storage)) == 1  # loser's blob compensated away
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(IdempotencyRecord)) == 1


def test_document_quota_per_project(
    client: TestClient, project_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from qurylys.core.config import Settings

    monkeypatch.setattr(service, "get_settings", lambda: Settings(max_documents_per_project=1))
    assert upload(client, project_id, make_pdf("q1")).status_code == 202
    r = upload(client, project_id, make_pdf("q2"))
    assert r.status_code == 429 and r.json()["type"].endswith("/quota-exceeded")


def test_active_job_cap_refuses_new_uploads(
    client: TestClient, project_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from qurylys.core.config import Settings

    monkeypatch.setattr(service, "get_settings", lambda: Settings(max_active_jobs=1))
    assert upload(client, project_id, make_pdf("c1")).status_code == 202
    assert upload(client, project_id, make_pdf("c2")).status_code == 429


def test_concurrent_upload_slots_are_capped(
    client: TestClient, project_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from qurylys.api import limits
    from qurylys.api.v1 import documents
    from qurylys.core.config import Settings

    monkeypatch.setattr(documents, "get_settings", lambda: Settings(max_concurrent_uploads=1))
    with limits.heavy_slot("upload", 1):  # another upload is in flight
        r = upload(client, project_id, make_pdf("s1"))
    assert r.status_code == 429 and r.json()["type"].endswith("/too-many-requests")
    assert upload(client, project_id, make_pdf("s1")).status_code == 202


def test_encrypted_and_corrupt_pdfs_still_rejected_via_isolated_inspect(
    client: TestClient, project_id: str
) -> None:
    import pymupdf

    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    doc.new_page()
    enc = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    assert upload(client, project_id, enc).status_code == 415
    r = upload(client, project_id, b"%PDF-1.4\ngarbage")
    assert r.status_code == 422 and r.json()["type"].endswith("/corrupt-pdf")
