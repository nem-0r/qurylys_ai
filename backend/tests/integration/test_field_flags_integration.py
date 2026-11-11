"""Field flags: pipeline output -> extracted_field.flags -> API -> findings -> review settles."""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload
from test_findings_api import by_rule, findings, validate

from qurylys.db.models import ExtractedField
from qurylys.jobs.runner import FieldOutput, PageOutput, PipelineOutput
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def _output() -> PipelineOutput:
    return PipelineOutput(
        pages=(PageOutput(1, Decimal("595.00"), Decimal("842.00"), 0, False, 5),),
        fields=(
            FieldOutput(
                field_name="total_amount", value_type="decimal", method="ocr", raw_value="3480",
                normalized_value="3480", normalized_decimal=Decimal("3480"),
                flags=("ocr_low_quality", "amount_words_mismatch", "needs_review",
                       "amount_words_value:3480500"),
            ),
            FieldOutput(
                field_name="contract_number", value_type="string", raw_value="15/СМР-2025",
                normalized_value="15/СМР-2025", flags=("match:fuzzy",),
            ),
            FieldOutput(field_name="currency", value_type="currency", raw_value="тенге",
                        normalized_value="KZT"),
        ),
        pipeline_version="test-1",
        doc_type="contract",
        stage_timings={"extract": 1},
    )  # fmt: skip


def test_flags_persist_surface_in_api_and_raise_findings(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    from conftest import make_pdf

    r = upload(client, project_id, make_pdf("c"), "c.pdf", form={"doc_type": "contract"})
    doc_id = r.json()["document_id"]
    run_job(
        uuid.UUID(r.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(_output()),
    )
    with session_factory() as s:
        rows = {f.field_name: f.flags for f in s.scalars(select(ExtractedField))}
    assert rows["currency"] == [] and rows["contract_number"] == ["match:fuzzy"]

    fields = {
        x["field_name"]: x
        for x in client.get(f"/api/v1/documents/{doc_id}/fields").json()["fields"]
    }
    assert fields["total_amount"]["flags"][:2] == ["ocr_low_quality", "amount_words_mismatch"]
    assert fields["currency"]["flags"] == []

    validate(client, project_id)
    found = findings(client, project_id)
    (words,) = by_rule(found, "contract.amount_words_mismatch.v1")
    assert Decimal(words["expected"]) == Decimal("3480500")
    assert Decimal(words["actual"]) == Decimal("3480")
    assert words["affected_field_ids"]
    (low,) = by_rule(found, "field.ocr_low_quality.v1")
    assert low["severity"] == "info" and low["details"]["field"] == "total_amount"
    (fuzzy,) = by_rule(found, "field.fuzzy_match.v1")
    assert fuzzy["details"]["field"] == "contract_number"

    # a human review settles the question: the findings are not reproduced and auto-resolve
    rv = client.post(
        f"/api/v1/documents/{doc_id}/fields/{fields['total_amount']['id']}/reviews",
        json={"action": "correct", "value": "3480500", "reason_code": "other",
              "comment": "по прописи", "expected_seq": 0},
    )  # fmt: skip
    assert rv.status_code == 201, rv.text
    validate(client, project_id)
    after = findings(client, project_id)
    assert by_rule(after, "contract.amount_words_mismatch.v1") == []
    assert by_rule(after, "field.ocr_low_quality.v1") == []
    assert len(by_rule(after, "field.fuzzy_match.v1")) == 1


def test_flags_on_boq_header_fields_raise_findings_without_comparison(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """An estimate's header fields (e.g. the customer) are reviewable too: their flags must not
    be dropped because the document is a BoQ, and the BoQ never becomes a 'contract'."""
    from conftest import make_pdf

    out = PipelineOutput(
        pages=(PageOutput(1, Decimal("595.00"), Decimal("842.00"), 0, False, 5),),
        fields=(
            FieldOutput(field_name="customer", value_type="party", method="ocr",
                        raw_value="ГУ Отдел строительства", normalized_value="Отдел строительства",
                        flags=("ocr_low_quality",)),
        ),
        pipeline_version="test-1",
        doc_type="boq",
        stage_timings={"extract": 1},
    )  # fmt: skip
    r = upload(client, project_id, make_pdf("b"), "b.pdf", form={"doc_type": "boq"})
    run_job(
        uuid.UUID(r.json()["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(out),
    )
    validate(client, project_id)
    found = findings(client, project_id)
    (low,) = by_rule(found, "field.ocr_low_quality.v1")
    assert low["details"]["field"] == "customer"
    assert "«Заказчик»" in low["explanation"]
    assert low["document_id"] == r.json()["document_id"]
    assert [f for f in found["items"] if f["rule_id"].startswith("compare.")] == []
