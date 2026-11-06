"""Losing model-derived fields on a failed fallback is not a human correction."""

import uuid
from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload
from test_findings_api import by_rule, findings, homoglyph_output, validate

from qurylys.jobs.runner import FieldOutput
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("status", ["open", "confirmed"])
def test_failed_llm_preserves_unlocated_finding_until_a_complete_recheck(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    status: str,
) -> None:
    from conftest import make_pdf

    receipt = upload(
        client, project_id, make_pdf("synthetic"), "llm.pdf", form={"doc_type": "contract"}
    ).json()
    base = replace(
        homoglyph_output(),
        fields=(
            FieldOutput(
                field_name="total_amount",
                value_type="decimal",
                method="llm",
                raw_value="1000",
                normalized_value="1000",
                normalized_decimal=Decimal("1000"),
            ),
        ),
    )
    run_job(
        uuid.UUID(receipt["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(base),
    )
    validate(client, project_id)
    (old,) = by_rule(findings(client, project_id), "llm.unlocated.v1")
    if status == "confirmed":
        changed = client.patch(
            f"/api/v1/findings/{old['id']}",
            json={"status": status, "expected_version": old["version"]},
        )
        assert changed.status_code == 200
    reprocess = client.post(f"/api/v1/documents/{receipt['document_id']}/reprocess")
    assert reprocess.status_code == 202
    run_job(
        uuid.UUID(reprocess.json()["id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(replace(base, fields=(), stage_errors={"llm": "model unavailable"})),
    )
    result = validate(client, project_id)
    assert client.get(f"/api/v1/findings/{old['id']}").json()["status"] == status
    (carried,) = by_rule(findings(client, project_id), "llm.unlocated.v1")
    assert carried["status"] == status and carried["details"]["not_rechecked"] is True
    assert result["counts"]["incomplete_inputs"][0]["stages"] == ["llm"]
    repaired = client.post(f"/api/v1/documents/{receipt['document_id']}/reprocess")
    assert repaired.status_code == 202
    run_job(
        uuid.UUID(repaired.json()["id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(replace(base, fields=(), stage_errors={})),
    )
    validate(client, project_id)
    assert not by_rule(findings(client, project_id), "llm.unlocated.v1")
    assert (
        client.get(f"/api/v1/findings/{carried['id']}").json()["status"] == "resolved_by_correction"
    )
