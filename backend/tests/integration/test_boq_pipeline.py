"""Upload a synthetic BoQ PDF, run the real worker pipeline, read the lines back."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from typing import Any

import pytest
from conftest import BACKEND
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload

from qurylys.db.models import BoqLine, JobStage
from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

SYNTHETIC = BACKEND.parent / "datasets" / "synthetic"


def process_boq(
    client: TestClient,
    project_id: str,
    sf: sessionmaker[Session],
    storage: LocalStorage,
    name: str,
    doc_type: str = "boq",
) -> tuple[str, Outcome]:
    r = upload(
        client,
        project_id,
        (SYNTHETIC / f"{name}.pdf").read_bytes(),
        f"{name}.pdf",
        form={"doc_type": doc_type},
    )
    assert r.status_code == 202, r.text
    outcome = run_job(
        uuid.UUID(r.json()["job_id"]),
        session_factory=sf,
        storage=storage,
        runner=PymupdfPipelineRunner(),
    )
    return r.json()["document_id"], outcome


@pytest.mark.parametrize(
    "name",
    ["boq_ru_grid", "boq_kk_grid", "boq_ru_borderless", "boq_ru_arith_error", "boq_kk_split_rows"],
)  # fmt: skip
def test_boq_lines_are_persisted_with_bboxes_and_goldens(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    name: str,
) -> None:
    doc_id, outcome = process_boq(client, project_id, session_factory, storage, name)
    assert outcome is Outcome.COMPLETED
    gold: dict[str, Any] = json.loads((SYNTHETIC / f"{name}.json").read_text(encoding="utf-8"))

    body = client.get(f"/api/v1/documents/{doc_id}/boq-lines").json()
    assert body["extraction_run_id"]
    lines = body["lines"]
    assert [ln["row_index"] for ln in lines] == list(range(len(lines)))
    items = [ln for ln in lines if ln["row_kind"] == "item"]
    assert len(items) == len(gold["expected_items"])
    for got, want in zip(items, gold["expected_items"], strict=True):
        assert got["item_code"] == want["item_code"]
        assert got["description"] == want["description"]
        assert got["unit_normalized"] == want["unit_normalized"]
        for key in ("quantity", "unit_price", "line_total"):
            assert Decimal(got[key]) == Decimal(want[key])
        assert got["table_mode"] == gold["table_mode"]
        assert got["section"] == want["section"]
        # raw text and parsed value side by side; every value cell keeps its bbox
        assert got["line_total_raw"] and got["quantity_raw"] and got["unit_raw"]
        for role in ("description", "quantity", "unit_price", "line_total"):
            bb = got["cells"][role]["bbox"]
            assert bb and bb[0] < bb[2] and bb[1] < bb[3]
            assert got["cells"][role]["page_no"] == 1
        assert got["page_width"] == 595.0 and got["page_height"] == 842.0
    kinds = {ln["row_kind"] for ln in lines}
    assert {"section", "total", "vat", "total_with_vat"} <= kinds
    assert Decimal(next(ln for ln in lines if ln["row_kind"] == "total")["line_total"]) == Decimal(
        gold["expected_totals"][0]["line_total"]
    )


def test_money_is_stored_as_numeric_not_float(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, _ = process_boq(client, project_id, session_factory, storage, "boq_ru_grid")
    with session_factory() as s:
        row = s.scalars(
            select(BoqLine).where(BoqLine.item_code == "2", BoqLine.row_kind == "item")
        ).one()
        assert row.quantity == Decimal("40.5") and isinstance(row.quantity, Decimal)
        assert row.line_total == Decimal("405000.0000")
        assert row.unit_raw == "куб.м" and row.unit_normalized == "м3"
        assert row.quantity_raw == "40,5" and row.line_total_raw == "405 000,00"
        assert row.method == "rule"
        # the printed "2" is a row number (no code column): flagged, plus the table mapping record
        assert set(row.parse_flags) == {
            "code_is_row_number", "table_schema:item", "column_confidence:1.00",
        }  # fmt: skip
        stage = s.scalars(select(JobStage).where(JobStage.stage == "tables")).one()
        assert stage.status == "succeeded"
    assert doc_id


def test_split_row_flags_survive_persistence(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, _ = process_boq(client, project_id, session_factory, storage, "boq_kk_split_rows")
    lines = {
        ln["item_code"]: ln
        for ln in client.get(f"/api/v1/documents/{doc_id}/boq-lines?row_kind=item").json()["lines"]
    }
    assert "continuation_merged" in lines["2"]["parse_flags"]
    assert "values_on_next_row" in lines["3"]["parse_flags"]


def test_contract_pdf_produces_no_boq_lines(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, outcome = process_boq(
        client, project_id, session_factory, storage, "contract_ru", doc_type="contract"
    )
    assert outcome is Outcome.COMPLETED
    assert client.get(f"/api/v1/documents/{doc_id}/boq-lines").json()["lines"] == []


def test_boq_lines_endpoint_unknown_document_and_run(client: TestClient) -> None:
    assert client.get(f"/api/v1/documents/{uuid.uuid4()}/boq-lines").status_code == 404
