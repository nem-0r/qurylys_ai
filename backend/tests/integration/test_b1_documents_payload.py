"""Review B3: the documents list/detail carry `latest_job` and `index_status` (no per-row calls)."""

from __future__ import annotations

import uuid

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload

from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def test_list_and_detail_expose_latest_job_and_index_status(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    a = upload(client, project_id, make_pdf("a")).json()
    b = upload(client, project_id, make_pdf("b")).json()
    run_job(
        uuid.UUID(a["job_id"]), session_factory=session_factory, storage=storage,
        runner=StubRunner(),
    )  # fmt: skip

    items = {
        d["id"]: d for d in client.get(f"/api/v1/projects/{project_id}/documents").json()["items"]
    }
    done, queued = items[a["document_id"]], items[b["document_id"]]
    assert done["latest_job"]["id"] == a["job_id"]
    assert done["latest_job"]["status"] == "COMPLETED" and done["latest_job"]["finished_at"]
    assert (
        queued["latest_job"]["status"] == "QUEUED" and queued["latest_job"]["finished_at"] is None
    )
    assert done["index_status"] == "not_indexed"

    detail = client.get(f"/api/v1/documents/{a['document_id']}").json()
    assert detail["latest_job"] == done["latest_job"] and detail["index_status"] == "not_indexed"

    # a reprocess becomes the latest job
    r = client.post(f"/api/v1/documents/{a['document_id']}/reprocess")
    assert r.status_code == 202
    detail = client.get(f"/api/v1/documents/{a['document_id']}").json()
    assert (
        detail["latest_job"]["id"] == r.json()["id"] and detail["latest_job"]["kind"] == "reprocess"
    )


def test_list_query_count_is_independent_of_row_count(
    client: TestClient, project_id: str, engine: Engine
) -> None:
    for i in range(4):
        upload(client, project_id, make_pdf(f"d{i}"))
    n: list[str] = []

    def hook(*args: object) -> None:
        n.append(str(args[2]))

    event.listen(engine, "before_cursor_execute", hook)
    try:
        client.get(f"/api/v1/projects/{project_id}/documents")
    finally:
        event.remove(engine, "before_cursor_execute", hook)
    assert len([s for s in n if s.lstrip().upper().startswith("SELECT")]) <= 4
