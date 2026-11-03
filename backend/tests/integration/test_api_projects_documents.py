import hashlib
import io
from pathlib import Path

import pytest
from conftest import RecordingEnqueuer, make_pdf
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from qurylys.core.config import Settings
from qurylys.db.models import Document, IdempotencyRecord, ProcessingJob
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def upload(
    client: TestClient,
    project_id: str,
    data: bytes,
    name: str = "a.pdf",
    *,
    form: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> Response:
    return client.post(
        f"/api/v1/projects/{project_id}/documents",
        files={"file": (name, io.BytesIO(data), "application/pdf")},
        data=form or {},
        headers=headers or {},
    )


def blobs(storage: LocalStorage) -> list[Path]:
    root = storage.local_path("originals", "x").parent
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def test_project_crud_and_pagination(client: TestClient) -> None:
    ids = [client.post("/api/v1/projects", json={"name": f"P{i}"}).json()["id"] for i in range(3)]
    page1 = client.get("/api/v1/projects?limit=2").json()
    assert [p["id"] for p in page1["items"]] == [ids[2], ids[1]]
    assert page1["next_cursor"]
    page2 = client.get(f"/api/v1/projects?limit=2&cursor={page1['next_cursor']}").json()
    assert [p["id"] for p in page2["items"]] == [ids[0]]
    assert page2["next_cursor"] is None
    assert client.get("/api/v1/projects?cursor=garbage").status_code == 400
    one = client.get(f"/api/v1/projects/{ids[0]}").json()
    assert one["document_count"] == 0
    assert one["allow_hosted_llm"] is False
    missing = client.get("/api/v1/projects/01a1a1d9-cef4-72ac-b6e6-fab7c9c0c3cc")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")


def test_upload_happy_path(
    client: TestClient,
    project_id: str,
    storage: LocalStorage,
    enqueuer: RecordingEnqueuer,
    session_factory: sessionmaker[Session],
) -> None:
    data = make_pdf("Договор")
    r = upload(client, project_id, data, "../../Договор.pdf", form={"doc_type": "contract"})
    assert r.status_code == 202, r.text
    body = r.json()
    assert r.headers["location"] == f"/api/v1/jobs/{body['job_id']}"
    assert body["job"]["status"] == "QUEUED"
    assert [str(j) for j in enqueuer.calls] == [body["job_id"]]

    doc = client.get(f"/api/v1/documents/{body['document_id']}").json()
    assert doc["sha256"] == hashlib.sha256(data).hexdigest()
    assert doc["filename_original"] == "Договор.pdf"
    assert doc["page_count"] == 1
    assert doc["doc_type"] == "contract"
    assert doc["status"] == "UPLOADED"

    with session_factory() as s:
        key = s.scalars(select(Document.storage_key)).one()
    assert key == f"{project_id}/{body['document_id']}/original.pdf"
    assert storage.local_path("originals", key).read_bytes() == data

    file_r = client.get(f"/api/v1/documents/{body['document_id']}/file")
    assert file_r.content == data
    assert file_r.headers["content-type"] == "application/pdf"
    assert file_r.headers["content-disposition"] == "inline"
    etag = file_r.headers["etag"]
    assert etag == f'"{doc["sha256"]}"'
    assert (
        client.get(
            f"/api/v1/documents/{body['document_id']}/file", headers={"If-None-Match": etag}
        ).status_code
        == 304
    )

    assert client.get(f"/api/v1/projects/{project_id}").json()["document_count"] == 1
    listed = client.get(f"/api/v1/projects/{project_id}/documents").json()["items"]
    assert [d["id"] for d in listed] == [body["document_id"]]
    assert client.get(f"/api/v1/jobs/{body['job_id']}").json()["status"] == "QUEUED"
    assert len(client.get(f"/api/v1/documents/{body['document_id']}/jobs").json()) == 1


def test_duplicate_in_project_is_409_but_other_project_ok(
    client: TestClient,
    project_id: str,
    storage: LocalStorage,
    session_factory: sessionmaker[Session],
) -> None:
    data = make_pdf("dup")
    first = upload(client, project_id, data).json()
    r = upload(client, project_id, data, "again.pdf")
    assert r.status_code == 409
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["existing_document_id"] == first["document_id"]
    assert r.json()["type"].endswith("/duplicate-document")
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 1
        assert s.scalar(select(func.count()).select_from(ProcessingJob)) == 1
    assert len(blobs(storage)) == 1

    other = client.post("/api/v1/projects", json={"name": "other"}).json()["id"]
    assert upload(client, other, data).status_code == 202
    assert len(blobs(storage)) == 2  # no cross-project blob dedup


def test_rejections_leave_nothing_behind(
    client: TestClient,
    project_id: str,
    storage: LocalStorage,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    assert upload(client, project_id, b"PK\x03\x04 not a pdf", "x.pdf").status_code == 415
    assert upload(client, project_id, b"", "empty.pdf").status_code == 415
    corrupt = upload(client, project_id, b"%PDF-1.7\nthis is truncated garbage")
    assert corrupt.status_code == 422
    assert corrupt.json()["type"].endswith("/corrupt-pdf")
    assert upload(client, project_id, make_pdf(), form={"doc_type": "weird"}).status_code == 422

    monkeypatch.setattr(
        "qurylys.api.v1.documents.get_settings", lambda: Settings(max_upload_bytes=1000)
    )
    big = upload(client, project_id, b"%PDF-" + b"0" * 5000)
    assert big.status_code == 413

    assert upload(client, "01a1a1d9-cef4-72ac-b6e6-fab7c9c0c3cc", make_pdf()).status_code == 404
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 0
    assert blobs(storage) == []
    assert list((tmp_path / "storage" / "tmp").iterdir()) == []


def test_encrypted_pdf_is_415(client: TestClient, project_id: str, tmp_path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    doc.new_page()
    enc = tmp_path / "enc.pdf"
    doc.save(str(enc), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    r = upload(client, project_id, enc.read_bytes())
    assert r.status_code == 415
    assert r.json()["type"].endswith("/encrypted-pdf")


def test_storage_failure_is_503_without_rows(
    client: TestClient,
    project_id: str,
    storage: LocalStorage,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from qurylys.storage import StorageError

    def boom(*a: object, **k: object) -> None:
        raise StorageError("disk full")

    monkeypatch.setattr(storage, "promote", boom)
    assert upload(client, project_id, make_pdf("x")).status_code == 503
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 0
        assert s.scalar(select(func.count()).select_from(ProcessingJob)) == 0


def test_broker_down_leaves_job_queued_for_sweeper(
    client: TestClient, project_id: str, enqueuer: RecordingEnqueuer
) -> None:
    enqueuer.fail = True
    r = upload(client, project_id, make_pdf("broker"))
    assert r.status_code == 202
    assert r.json()["job"]["status"] == "QUEUED"
    assert client.get(f"/api/v1/jobs/{r.json()['job_id']}").json()["status"] == "QUEUED"


def test_idempotency_key_replays_and_detects_mismatch(
    client: TestClient,
    project_id: str,
    enqueuer: RecordingEnqueuer,
    session_factory: sessionmaker[Session],
) -> None:
    data = make_pdf("idem")
    headers = {"Idempotency-Key": "4a1b6c7e-0000-4000-8000-000000000001"}
    first = upload(client, project_id, data, headers=headers)
    again = upload(client, project_id, data, "renamed.pdf", headers=headers)
    assert first.status_code == again.status_code == 202
    assert first.json() == again.json()
    assert len(enqueuer.calls) == 1
    clash = upload(client, project_id, make_pdf("different"), headers=headers)
    assert clash.status_code == 422
    assert clash.json()["type"].endswith("/idempotency-key-mismatch")
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 1
        assert s.scalar(select(func.count()).select_from(IdempotencyRecord)) == 1
