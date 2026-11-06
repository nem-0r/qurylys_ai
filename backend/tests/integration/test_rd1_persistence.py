"""RD1: an unstorable number rejects its cell, never the job; no other line is lost."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from conftest import BACKEND
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner, sample_output
from test_api_projects_documents import upload
from test_boq_pipeline import process_boq

from qurylys.db.models import BoqLine, JobStage, ProcessingJob
from qurylys.extraction.rules.boq import BoqLineRecord
from qurylys.jobs.service import Outcome, run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

RP = BACKEND.parent / "datasets" / "synthetic" / "real_patterns"


def record(i: int, **over: object) -> BoqLineRecord:
    base: dict[str, object] = dict(
        row_index=i, row_kind="item", page_no=1, table_mode="borderless", item_code=str(i),
        description=f"line {i}", unit_raw="м3", unit_normalized="м3", quantity=Decimal(1),
        unit_price=Decimal(2), line_total=Decimal(2), quantity_raw="1", unit_price_raw="2",
        line_total_raw="2", section=None, flags=(), row_bbox=(1.0, 1.0, 100.0, 12.0), cells={},
    )  # fmt: skip
    base.update(over)
    return BoqLineRecord(**base)  # type: ignore[arg-type]


def test_overflow_in_extracted_lines_does_not_fail_the_job(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """The extractor flags real overflow; here the persistence guard is the only defence: the
    record carries Decimals that NUMERIC(20,6)/(20,4) cannot hold."""
    from dataclasses import replace

    lines = (
        record(0),
        record(1, quantity=Decimal("1" + "0" * 14), quantity_raw="100 000 000 000 000"),
        record(2, line_total=Decimal("1" + "0" * 16), line_total_raw="x"),
        record(3, unit_price=Decimal("Infinity")),
        record(4, quantity=Decimal("99999999999999.999999")),  # the largest storable value
    )
    runner = StubRunner(replace(sample_output(), boq_lines=lines))
    r = upload(
        client, project_id, (RP.parent / "boq_ru_grid.pdf").read_bytes(), "x.pdf",
        form={"doc_type": "boq"},
    )  # fmt: skip
    outcome = run_job(
        uuid.UUID(r.json()["job_id"]), session_factory=session_factory, storage=storage,
        runner=runner,
    )  # fmt: skip
    assert outcome is Outcome.PARTIAL
    with session_factory() as s:
        rows = list(s.scalars(select(BoqLine).order_by(BoqLine.row_index)))
        assert [x.row_index for x in rows] == [0, 1, 2, 3, 4]  # every line kept
        assert rows[1].quantity is None and rows[1].quantity_raw == "100 000 000 000 000"
        assert "numeric_out_of_range:quantity" in rows[1].parse_flags
        assert rows[2].line_total is None and rows[2].quantity == Decimal(1)
        assert rows[3].unit_price is None
        assert rows[4].quantity == Decimal("99999999999999.999999")
        stage = s.scalars(select(JobStage).where(JobStage.stage == "tables")).one()
        assert stage.status == "failed" and "numeric_out_of_range" in (stage.error_detail or "")
        job = s.get_one(ProcessingJob, uuid.UUID(r.json()["job_id"]))
        assert job.status == "PARTIALLY_COMPLETED"


def test_real_pattern_pdf_with_overflow_is_partial_and_keeps_other_rows(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, outcome = process_boq(
        client, project_id, session_factory, storage, "real_patterns/rp_numeric_edge"
    )
    assert outcome is Outcome.PARTIAL
    lines = client.get(f"/api/v1/documents/{doc_id}/boq-lines?row_kind=item").json()["lines"]
    assert len(lines) == 6
    by_code = {ln["item_code"]: ln for ln in lines}
    assert by_code["ЗЗ-2"]["quantity"] is None
    assert by_code["ЗЗ-2"]["quantity_raw"] == "123 456 789 012 345"
    assert "numeric_out_of_range" in by_code["ЗЗ-2"]["parse_flags"]
    assert "multi_value_cell" in by_code["ЗЗ-3"]["parse_flags"]
    assert Decimal(by_code["ЗЗ-6"]["line_total"]) == Decimal("12")
    with session_factory() as s:
        stage = s.scalars(select(JobStage).where(JobStage.stage == "tables")).one()
        assert stage.status == "failed"
        assert "numeric_out_of_range" in (stage.error_detail or "")
