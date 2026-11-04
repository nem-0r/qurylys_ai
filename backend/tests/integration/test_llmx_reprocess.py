"""reprocess with methods ["rule","llm"]: the LLM fills only what the rules could not read."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from conftest import BACKEND
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload

from qurylys.core.config import Settings
from qurylys.db.models import ExtractionRun, JobAttempt, Project
from qurylys.db.research_models import LlmCallLedger
from qurylys.inference.base import CallPurpose, LlmProvider
from qurylys.inference.budget import BudgetGuard
from qurylys.inference.mock import MockLlm
from qurylys.jobs import runner as runner_module
from qurylys.jobs import tasks
from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner
from qurylys.research.ledger import DbLedgerWriter
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

SYNTHETIC = BACKEND.parent / "datasets" / "synthetic"
UNPARSABLE = "Срок выполнения работ:"  # removing the label makes the deadline rule give up


def variant_pdf() -> bytes:
    """contract_ru.pdf with the deadline label redacted (text really removed)."""
    doc = pymupdf.open(SYNTHETIC / "contract_ru.pdf")  # type: ignore[no-untyped-call]
    page = doc[0]
    rects = page.search_for(UNPARSABLE)
    assert rects, "fixture text changed"
    for r in rects:
        page.add_redact_annot(r)
    page.apply_redactions()
    data: bytes = doc.tobytes()
    return data


ProviderFactory = Callable[[Path], tuple[LlmProvider | None, str | None]]


@pytest.fixture
def wire(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> Iterator[Callable[[ProviderFactory], None]]:
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(tasks, "_storage", lambda: storage)

    def install(factory: ProviderFactory) -> None:
        runner_module.set_runner(PymupdfPipelineRunner(llm_provider_factory=factory))

    install(lambda _p: (None, "not configured"))
    yield install
    runner_module.set_runner(None)


def processed_doc(client: TestClient, project_id: str, data: bytes) -> str:
    r = upload(client, project_id, data, "c.pdf")
    assert r.status_code == 202, r.text
    assert tasks.process_document(r.json()["job_id"]) in {"completed", "partial"}
    return str(r.json()["document_id"])


def fields(client: TestClient, doc_id: str) -> dict[str, dict[str, Any]]:
    body = client.get(f"/api/v1/documents/{doc_id}/fields").json()
    return {f["field_name"]: f for f in body["fields"]}


def guarded(
    sf: sessionmaker[Session], llm: MockLlm, project_id: str
) -> Callable[[Path], tuple[LlmProvider | None, str | None]]:
    guard = BudgetGuard(
        llm,
        DbLedgerWriter(sf),
        hosted_enabled=False,
        budget_usd=0,
        purpose=CallPurpose.EXTRACTION,
        project_id=project_id,
    )
    return lambda _p: (guard, None)


def test_reprocess_with_llm_fills_only_the_unparsable_field(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    wire: Callable[[ProviderFactory], None],
) -> None:
    doc_id = processed_doc(client, project_id, variant_pdf())
    first = fields(client, doc_id)
    assert first["completion_deadline"]["normalized_value"] is None  # rules gave up
    rule_values = {n: f["normalized_value"] for n, f in first.items() if n != "completion_deadline"}
    assert rule_values["contract_number"] == "15/СМР-2025"

    # The model also "answers" fields the rules already found, with different values: ignored.
    llm = MockLlm(
        queue=[
            {
                "completion_deadline": "2025-12-31",
                "contract_number": "HALLUCINATED-1",
                "total_amount": "1.00",
            }
        ]
    )
    wire(guarded(session_factory, llm, project_id))
    with session_factory() as s:
        before = s.scalar(select(func.count()).select_from(LlmCallLedger)) or 0

    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule", "llm"]})
    assert r.status_code == 202, r.text
    assert tasks.process_document(r.json()["id"]) == "completed"

    (req,) = llm.calls
    assert list(req.json_schema["properties"]) == ["completion_deadline"]

    second = fields(client, doc_id)
    dl = second["completion_deadline"]
    assert dl["method"] == "llm" and dl["rule_id"] == "llm.extract.llmx-v2"
    assert dl["normalized_value"] == "2025-12-31" or "2025-12-31" in str(dl["normalized_value"])
    assert dl["evidence_status"] == "located"
    (ev,) = dl["evidence"]
    assert ev["text_span"] == "31.12.2025" and len(ev["bbox"]) == 4
    for name, value in rule_values.items():
        assert second[name]["normalized_value"] == value
        assert second[name]["method"] == "rule"

    with session_factory() as s:
        run = s.scalars(select(ExtractionRun).order_by(ExtractionRun.created_at.desc())).first()
        assert run is not None
        assert "llm" in run.methods and "llmx-v2:mock/mock-model" in run.pipeline_version
        # round-2 #12: invocation metadata and the raw model response are kept for audit
        assert run.provider == "mock" and run.model_id == "mock-model"
        assert run.prompt_version == "llmx-v2" and run.params is not None
        assert run.raw_output is not None
        assert "HALLUCINATED-1" in run.raw_output["raw_text"]
        rows = s.scalars(
            select(LlmCallLedger).order_by(LlmCallLedger.created_at.desc()).limit(1)
        ).all()
        after = s.scalar(select(func.count()).select_from(LlmCallLedger)) or 0
    assert after == before + 1
    assert rows[0].purpose == "extraction" and rows[0].outcome == "ok"
    assert rows[0].config["model_id"] == "mock-model"
    assert str(rows[0].project_id) == project_id


def test_unlocated_llm_value_is_stored_flagged(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    wire: Callable[[ProviderFactory], None],
) -> None:
    doc_id = processed_doc(client, project_id, variant_pdf())
    llm = MockLlm(queue=[{"completion_deadline": "2031-01-01"}])  # not in the document
    wire(guarded(session_factory, llm, project_id))
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule", "llm"]})
    tasks.process_document(r.json()["id"])
    dl = fields(client, doc_id)["completion_deadline"]
    assert dl["method"] == "llm" and dl["evidence_status"] == "unlocated"
    assert dl["evidence"] == []


def test_invalid_json_is_a_stage_error_and_field_stays_empty(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    wire: Callable[[ProviderFactory], None],
) -> None:
    doc_id = processed_doc(client, project_id, variant_pdf())
    wire(guarded(session_factory, MockLlm(queue=["{not json"]), project_id))
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule", "llm"]})
    assert tasks.process_document(r.json()["id"]) == "partial"
    job = client.get(f"/api/v1/jobs/{r.json()['id']}").json()
    assert job["status"] == "PARTIALLY_COMPLETED"
    with session_factory() as s:
        attempt = s.scalars(
            select(JobAttempt).where(JobAttempt.job_id == uuid.UUID(r.json()["id"]))
        ).one()
    assert attempt.error is not None and attempt.error["llm"].startswith("invalid_json")
    dl = fields(client, doc_id)["completion_deadline"]
    assert dl["normalized_value"] is None and dl["method"] == "rule"


def test_plain_reprocess_after_llm_run_does_not_call_the_llm(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    wire: Callable[[ProviderFactory], None],
) -> None:
    doc_id = processed_doc(client, project_id, variant_pdf())
    llm = MockLlm(queue=[{"completion_deadline": "2025-12-31"}])
    wire(guarded(session_factory, llm, project_id))
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule", "llm"]})
    tasks.process_document(r.json()["id"])
    assert len(llm.calls) == 1
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", json={"methods": ["rule"]})
    tasks.process_document(r.json()["id"])
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess")  # default body
    tasks.process_document(r.json()["id"])
    assert len(llm.calls) == 1
    assert fields(client, doc_id)["completion_deadline"]["normalized_value"] is None


def test_methods_validation(
    client: TestClient, project_id: str, wire: Callable[[ProviderFactory], None]
) -> None:
    doc_id = processed_doc(client, project_id, variant_pdf())
    url = f"/api/v1/documents/{doc_id}/reprocess"
    assert client.post(url, json={"methods": ["llm"]}).status_code == 422
    assert client.post(url, json={"methods": ["rule", "vlm"]}).status_code == 422
    assert client.post(url, json={"methods": []}).status_code == 422
    assert client.post(url, json={"methods": ["rule", "llm", "llm"]}).status_code == 202


def test_hosted_extraction_requires_project_opt_in(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    wire: Callable[[ProviderFactory], None],
) -> None:
    doc_id = processed_doc(client, project_id, variant_pdf())
    hosted = Settings(
        extraction_llm_provider="openai_compatible",
        extraction_llm_base_url="https://api.openai.com/v1",
        hosted_llm_enabled=True,
    )
    monkeypatch.setattr("qurylys.api.v1.documents.get_settings", lambda: hosted)
    url = f"/api/v1/documents/{doc_id}/reprocess"
    r = client.post(url, json={"methods": ["rule", "llm"]})
    assert r.status_code == 422
    with session_factory() as s:
        s.get_one(Project, uuid.UUID(project_id)).allow_hosted_llm = True
        s.commit()
    assert client.post(url, json={"methods": ["rule", "llm"]}).status_code == 202
