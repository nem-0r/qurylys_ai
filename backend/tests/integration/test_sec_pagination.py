"""Finding #17: job and review histories are capped and cursor-paginated."""

import uuid

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload

from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.fixture
def processed(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> str:
    body = upload(client, project_id, make_pdf("hist")).json()
    run_job(
        uuid.UUID(body["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(),
    )
    return str(body["document_id"])


def test_reviews_inline_are_capped_and_fully_pageable(client: TestClient, processed: str) -> None:
    doc = processed
    fields = client.get(f"/api/v1/documents/{doc}/fields").json()["fields"]
    amount = next(f for f in fields if f["field_name"] == "total_amount")
    n = 25
    for i in range(n):
        r = client.post(
            f"/api/v1/documents/{doc}/fields/{amount['id']}/reviews",
            json={
                "action": "correct",
                "expected_seq": i,
                "value": str(1000 + i),
                "reason_code": "wrong_value",
            },
        )
        assert r.status_code == 201, r.text

    after = client.get(f"/api/v1/documents/{doc}/fields").json()["fields"]
    f = next(x for x in after if x["field_name"] == "total_amount")
    assert f["review_seq"] == n  # latest review still drives the current value
    assert f["current_value"] == "1024.00"
    assert len(f["reviews"]) == 20 and f["reviews_truncated"] is True
    assert [r["seq"] for r in f["reviews"]] == list(range(6, 26))  # oldest-first window

    seen: list[int] = []
    cursor: str | None = None
    while True:
        url = f"/api/v1/documents/{doc}/fields/{amount['id']}/reviews?limit=10"
        page = client.get(url + (f"&cursor={cursor}" if cursor else "")).json()
        seen += [r["seq"] for r in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == list(range(n, 0, -1))  # newest first, nothing lost or repeated


def test_unreviewed_fields_are_not_truncated(client: TestClient, processed: str) -> None:
    fields = client.get(f"/api/v1/documents/{processed}/fields").json()["fields"]
    assert all(f["reviews"] == [] and f["reviews_truncated"] is False for f in fields)


def test_job_history_paginated_with_header_cursor(
    client: TestClient,
    processed: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    for _ in range(3):
        r = client.post(f"/api/v1/documents/{processed}/reprocess")
        assert r.status_code == 202
        run_job(
            uuid.UUID(r.json()["id"]),
            session_factory=session_factory,
            storage=storage,
            runner=StubRunner(),
        )
    all_jobs = client.get(f"/api/v1/documents/{processed}/jobs")
    assert len(all_jobs.json()) == 4 and "x-next-cursor" not in all_jobs.headers
    first = client.get(f"/api/v1/documents/{processed}/jobs?limit=3")
    assert len(first.json()) == 3 and first.headers["x-next-cursor"]
    rest = client.get(
        f"/api/v1/documents/{processed}/jobs?limit=3&cursor={first.headers['x-next-cursor']}"
    )
    assert len(rest.json()) == 1 and "x-next-cursor" not in rest.headers
    assert {j["id"] for j in first.json() + rest.json()} == {j["id"] for j in all_jobs.json()}
    assert all(j["attempts"] == 1 for j in all_jobs.json())


def test_job_listing_uses_constant_query_count(
    client: TestClient,
    processed: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    from sqlalchemy import event

    from qurylys.db.session import get_db

    for _ in range(3):
        r = client.post(f"/api/v1/documents/{processed}/reprocess")
        run_job(
            uuid.UUID(r.json()["id"]),
            session_factory=session_factory,
            storage=storage,
            runner=StubRunner(),
        )
    counter = [0]

    def count(*_a: object) -> None:
        counter[0] += 1

    engine = session_factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", count)
    try:
        assert client.get(f"/api/v1/documents/{processed}/jobs").status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert counter[0] <= 5  # document + page of jobs + counts + timings (not 2 per job)
    del get_db
