"""Finding #2: a repeated approve must never revert a human correction."""

from __future__ import annotations

import uuid

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload

from qurylys.db.models import FieldReview
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def _review(client: TestClient, doc_id: str, field_id: str, **body: object):  # type: ignore[no-untyped-def]
    return client.post(f"/api/v1/documents/{doc_id}/fields/{field_id}/reviews", json=body)


def _current(client: TestClient, doc_id: str, name: str) -> str | None:
    fields = client.get(f"/api/v1/documents/{doc_id}/fields").json()["fields"]
    value: str | None = next(f for f in fields if f["field_name"] == name)["current_value"]
    return value


@pytest.fixture
def doc(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> tuple[str, str]:
    body = upload(client, project_id, make_pdf("b1")).json()
    run_job(
        uuid.UUID(body["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(),
    )
    fields = client.get(f"/api/v1/documents/{body['document_id']}/fields").json()["fields"]
    return body["document_id"], next(f for f in fields if f["field_name"] == "total_amount")["id"]


def test_second_approve_after_correct_approve_keeps_the_correction(
    client: TestClient, doc: tuple[str, str], session_factory: sessionmaker[Session]
) -> None:
    doc_id, fid = doc
    assert _current(client, doc_id, "total_amount") == "1250000.00"
    corr = _review(
        client,
        doc_id,
        fid,
        action="correct",
        expected_seq=0,
        value="1300000",
        reason_code="wrong_value",
    )
    assert corr.status_code == 201
    first = _review(client, doc_id, fid, action="approve", expected_seq=1)
    assert first.status_code == 201
    assert first.json()["resulting_value"] == "1300000.00"
    again = _review(client, doc_id, fid, action="approve", expected_seq=2)
    # idempotent no-op: same row, nothing written, value untouched
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert _current(client, doc_id, "total_amount") == "1300000.00"
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(FieldReview)) == 2


def test_approve_after_reject_restores_the_prediction(
    client: TestClient, doc: tuple[str, str]
) -> None:
    doc_id, fid = doc
    assert (
        _review(
            client, doc_id, fid, action="reject", expected_seq=0, reason_code="wrong_field"
        ).status_code
        == 201
    )
    ok = _review(client, doc_id, fid, action="approve", expected_seq=1)
    assert ok.status_code == 201
    assert _current(client, doc_id, "total_amount") == "1250000.00"
