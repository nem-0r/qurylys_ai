"""A contract's annex table yields no boq_line rows; the job stays COMPLETED with a stage note."""

from __future__ import annotations

import uuid
from dataclasses import replace
from decimal import Decimal

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner, sample_output
from test_api_projects_documents import upload

from qurylys.db.models import BoqLine, JobStage, ProcessingJob
from qurylys.extraction.rules.boq import BOQ_LINES_SKIPPED_NOTE, BoqLineRecord
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def _line() -> BoqLineRecord:
    return BoqLineRecord(
        0, "item", 1, "borderless", "1", "x", None, None, Decimal(1), None, None, "1", None, None,
        None, ("table_schema:item", "column_confidence:0.31"), (0.0, 0.0, 1.0, 1.0), {},
    )  # fmt: skip


@pytest.mark.parametrize(("doc_type", "expected_lines"), [("contract", 0), ("boq", 1)])
def test_boq_lines_persisted_only_for_boq(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    doc_type: str,
    expected_lines: int,
) -> None:
    r = upload(client, project_id, make_pdf(doc_type), form={"doc_type": doc_type}).json()
    out = replace(sample_output(), boq_lines=(_line(),), doc_type="unknown")
    run_job(
        uuid.UUID(r["job_id"]), session_factory=session_factory, storage=storage,
        runner=StubRunner(out),
    )  # fmt: skip
    with session_factory() as s:
        job = s.get_one(ProcessingJob, uuid.UUID(r["job_id"]))
        assert job.status == "COMPLETED"
        assert s.scalar(select(func.count()).select_from(BoqLine)) == expected_lines
        stage = s.scalar(select(JobStage).where(JobStage.stage == "tables"))
        if doc_type == "contract":
            assert stage is not None and stage.status == "succeeded"
            assert (stage.error_detail or "").startswith(BOQ_LINES_SKIPPED_NOTE)
        else:
            assert stage is None
