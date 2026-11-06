"""Analyzer corrections commit first, then refresh deterministic findings exactly once."""

import uuid
from dataclasses import replace
from typing import Any

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload
from test_findings_api import by_rule, findings, homoglyph_output, validate

from qurylys.api.v1 import documents
from qurylys.db.models import ExtractedField, FieldReview, ValidationRun
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage
from qurylys.validation import service

pytestmark = pytest.mark.integration


@pytest.fixture
def contract(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> tuple[str, str]:
    receipt = upload(
        client, project_id, make_pdf("synthetic contract"), form={"doc_type": "contract"}
    ).json()
    run_job(
        uuid.UUID(receipt["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(homoglyph_output()),
    )
    fields = client.get(f"/api/v1/documents/{receipt['document_id']}/fields").json()["fields"]
    field_id = next(f["id"] for f in fields if f["field_name"] == "contract_number")
    return receipt["document_id"], field_id


def correct(client: TestClient, contract: tuple[str, str], seq: int = 0) -> Any:
    doc_id, field_id = contract
    return client.post(
        f"/api/v1/documents/{doc_id}/fields/{field_id}/reviews",
        json={
            "action": "correct",
            "value": "15/СМР-2025",
            "reason_code": "ocr_error",
            "expected_seq": seq,
        },
    )


def test_analyzer_correction_updates_findings_without_a_separate_validate_request(
    client: TestClient,
    project_id: str,
    contract: tuple[str, str],
    session_factory: sessionmaker[Session],
) -> None:
    first = validate(client, project_id)
    (old,) = by_rule(findings(client, project_id), "contract.number_homoglyph.v1")
    response = correct(client, contract)
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["revalidation"]["status"] == "completed"
    current = findings(client, project_id)
    assert current["run"]["id"] == receipt["revalidation"]["run_id"] != first["id"]
    assert by_rule(current, "contract.number_homoglyph.v1") == []
    assert client.get(f"/api/v1/findings/{old['id']}").json()["status"] == "resolved_by_correction"

    # A lost-response replay with the old sequence is refused, not applied/revalidated again.
    assert correct(client, contract).status_code == 409
    assert correct(client, contract, seq=1).status_code == 422  # unchanged canonical value
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(ValidationRun)) == 2
        assert db.scalar(select(func.count()).select_from(FieldReview)) == 1
        field = db.get_one(ExtractedField, uuid.UUID(contract[1]))
        assert field.normalized_value == "15/CMP-2025"  # immutable original prediction
        latest = db.scalar(select(FieldReview))
        assert latest is not None and latest.resulting_value == "15/СМР-2025"


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_other_review_actions_do_not_create_validation_runs(
    client: TestClient,
    contract: tuple[str, str],
    session_factory: sessionmaker[Session],
    action: str,
) -> None:
    path = f"/api/v1/documents/{contract[0]}/fields/{contract[1]}/reviews"
    response = client.post(path, json={"action": action, "expected_seq": 0})
    assert response.status_code == 201 and response.json()["revalidation"] is None
    if action == "approve":
        repeat = client.post(path, json={"action": action, "expected_seq": 1})
        assert repeat.status_code == 200 and repeat.json()["id"] == response.json()["id"]
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(ValidationRun)) == 0
        assert db.scalar(select(func.count()).select_from(FieldReview)) == 1


def test_failed_validation_does_not_rollback_the_committed_correction(
    client: TestClient,
    project_id: str,
    contract: tuple[str, str],
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    validate(client, project_id)
    (old,) = by_rule(findings(client, project_id), "contract.number_homoglyph.v1")

    def fail_rules(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("synthetic rules failure")

    monkeypatch.setattr(service, "evaluate", fail_rules)
    response = correct(client, contract)
    assert response.status_code == 201, response.text
    receipt = response.json()
    assert receipt["corrected_value"] == "15/СМР-2025"
    assert receipt["revalidation"]["status"] == "failed"
    assert client.get(f"/api/v1/findings/{old['id']}").json()["status"] == "open"
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(FieldReview)) == 1
        failed = db.get_one(ValidationRun, uuid.UUID(receipt["revalidation"]["run_id"]))
        assert failed.status == "failed"
    assert correct(client, contract).status_code == 409


def test_connection_failure_after_review_commit_returns_a_detached_success_receipt(
    client: TestClient,
    contract: tuple[str, str],
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def lose_validation_connection(db: Session, project_id: uuid.UUID) -> None:
        db.rollback()  # expires all ORM objects, including the committed review
        db.expire_all()

        def reject_read(*args: Any, **kwargs: Any) -> None:
            raise ConnectionError("synthetic secret connection details")

        monkeypatch.setattr(db, "execute", reject_read)
        raise ConnectionError("synthetic secret connection details")

    monkeypatch.setattr(documents.validation_service, "run_validation", lose_validation_connection)
    response = correct(client, contract)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["seq"] == 1 and body["corrected_value"] == "15/СМР-2025"
    assert body["revalidation"] == {"status": "unconfirmed", "run_id": None}
    assert "secret" not in response.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(FieldReview)) == 1
        assert db.scalar(select(func.count()).select_from(ValidationRun)) == 0


def test_partial_extraction_is_not_reported_as_a_complete_recheck(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    receipt = upload(
        client, project_id, make_pdf("synthetic partial contract"), form={"doc_type": "contract"}
    ).json()
    run_job(
        uuid.UUID(receipt["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(replace(homoglyph_output(), stage_errors={"llm": "unavailable"})),
    )
    fields = client.get(f"/api/v1/documents/{receipt['document_id']}/fields").json()["fields"]
    fid = next(f["id"] for f in fields if f["field_name"] == "contract_number")
    response = correct(client, (receipt["document_id"], fid))
    assert response.status_code == 201, response.text
    assert response.json()["revalidation"]["status"] == "incomplete"
    latest = findings(client, project_id)["run"]
    assert latest["id"] == response.json()["revalidation"]["run_id"]
    assert latest["counts"]["incomplete_inputs"]
