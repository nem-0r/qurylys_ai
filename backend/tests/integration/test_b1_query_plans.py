"""Finding #24: the hot list / aggregate queries are served by an index, without a Sort.

Planner statistics on an empty throwaway database favour sequential scans, so scans that ignore
indexes are disabled for the EXPLAIN: what is verified is that an index EXISTS whose column order
matches the query's WHERE + ORDER BY (otherwise the plan would still need a Sort node).
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import Select, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.engine import Engine

from qurylys.db.models import Document, ProcessingJob, ValidationFinding
from qurylys.db.research_models import LlmCallLedger

pytestmark = pytest.mark.integration

ID = uuid.uuid4()


def _plan(engine: Engine, stmt: Select[Any]) -> str:
    sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    with engine.connect() as conn:
        conn.exec_driver_sql("SET enable_seqscan = off")
        conn.exec_driver_sql("SET enable_bitmapscan = off")
        rows = conn.exec_driver_sql(f"EXPLAIN {sql}").all()
        conn.rollback()
    plan = "\n".join(r[0] for r in rows)
    print(f"\n--- {sql[:90]}...\n{plan}")
    return plan


def _keyset(model: Any, where: Any) -> Select[Any]:
    return select(model).where(where).order_by(model.created_at.desc(), model.id.desc()).limit(51)


def test_document_list_uses_the_composite_index_without_sort(engine: Engine) -> None:
    plan = _plan(engine, _keyset(Document, Document.project_id == ID))
    assert "ix_document_project_id_created_at_id" in plan and "Sort" not in plan


def test_job_list_and_latest_job_use_the_composite_index_without_sort(engine: Engine) -> None:
    plan = _plan(engine, _keyset(ProcessingJob, ProcessingJob.document_id == ID))
    assert "ix_processing_job_document_id_created_at_id" in plan and "Sort" not in plan
    latest = (
        select(ProcessingJob)
        .where(ProcessingJob.document_id.in_([ID, uuid.uuid4()]))
        .order_by(
            ProcessingJob.document_id, ProcessingJob.created_at.desc(), ProcessingJob.id.desc()
        )
        .ext(distinct_on(ProcessingJob.document_id))
    )
    assert "ix_processing_job_document_id_created_at_id" in _plan(engine, latest)


def test_findings_page_uses_the_composite_index_without_sort(engine: Engine) -> None:
    plan = _plan(engine, _keyset(ValidationFinding, ValidationFinding.validation_run_id == ID))
    assert "ix_validation_finding_run_created_at_id" in plan and "Sort" not in plan


def test_ledger_cost_sum_by_run_uses_an_index(engine: Engine) -> None:
    stmt = select(func.coalesce(func.sum(LlmCallLedger.cost_usd), 0)).where(
        LlmCallLedger.experiment_run_id == ID
    )
    assert "ix_llm_call_ledger_run_attempt" in _plan(engine, stmt)
    timeline = (
        select(LlmCallLedger)
        .where(LlmCallLedger.experiment_run_id == ID, LlmCallLedger.model_call_id.is_not(None))
        .order_by(LlmCallLedger.attempt_no, LlmCallLedger.created_at)
    )
    assert "Sort" not in _plan(engine, timeline)
