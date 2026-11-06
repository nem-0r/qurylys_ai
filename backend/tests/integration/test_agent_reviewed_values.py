"""N-03: the assistant must see the reviewer-corrected value as the primary value."""

import json
import uuid
from collections.abc import Iterator

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_agent_chat import wire
from test_api_projects_documents import upload

from qurylys.agents.testing import ai
from qurylys.api.main import app
from qurylys.api.v1 import chat as chat_api
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _cleanup() -> Iterator[None]:
    yield
    for dep in (
        chat_api.get_chat_settings,
        chat_api.get_chat_factory,
        chat_api.get_chat_ledger,
        chat_api.get_index,
        chat_api.get_embedder,
    ):
        app.dependency_overrides.pop(dep, None)


def _tool_payloads(model, name: str) -> list[dict]:  # type: ignore[no-untyped-def,type-arg]
    out = []
    for msg in model.seen[-1]:
        if getattr(msg, "type", "") == "tool" and getattr(msg, "name", "") == name:
            out.append(msg.content)
    return out


def test_tools_return_reviewed_value_with_original_and_review_metadata(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    body = upload(client, project_id, make_pdf("amt")).json()
    doc_id = body["document_id"]
    run_job(
        uuid.UUID(body["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(),
    )
    fields = {
        f["field_name"]: f
        for f in client.get(f"/api/v1/documents/{doc_id}/fields").json()["fields"]
    }
    amount = fields["total_amount"]
    assert amount["normalized_value"] == "1250000.00"
    r = client.post(
        f"/api/v1/documents/{doc_id}/fields/{amount['id']}/reviews",
        json={
            "action": "correct",
            "expected_seq": 0,
            "value": "1300000",
            "reason_code": "wrong_value",
        },
    )
    assert r.status_code == 201, r.text

    model = wire(
        session_factory,
        [
            ai(
                "",
                [
                    ("get_extracted_fields", {"document_id": doc_id}),
                    (
                        "retrieve_source_evidence",
                        {"document_id": doc_id, "field_name": "total_amount"},
                    ),
                ],
            ),
            ai("Сумма 1 300 000,00 (исправлено проверяющим, изначально 1 250 000,00)."),
        ],
    )
    resp = client.post(f"/api/v1/projects/{project_id}/chat", json={"message": "сумма?"})
    assert resp.status_code == 200, resp.text

    (fields_raw,) = _tool_payloads(model, "get_extracted_fields")
    (evidence_raw,) = _tool_payloads(model, "retrieve_source_evidence")
    for raw in (fields_raw, evidence_raw):
        assert "1300000.00" in raw and "1250000.00" in raw
        assert "was_corrected_by_reviewer" in raw
    # structured assertions on the JSON embedded in the (delimited) tool output
    for raw, picker in ((fields_raw, True), (evidence_raw, False)):
        data = json.loads(raw.splitlines()[1])["data"]
        item = (
            next(i for i in data["items"] if i["field_name"] == "total_amount") if picker else data
        )
        assert item["current_value"] == "1300000.00"
        assert item["original_extracted_value"] == "1250000.00"
        assert item["review_status"] == "correct"
        assert item["was_corrected_by_reviewer"] is True
        assert "corrected" in item["note"]
