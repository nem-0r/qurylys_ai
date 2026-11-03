"""Upload a synthetic PDF through the API, run the real worker task, read the fields back."""

import json
from typing import Any

import pytest
from conftest import BACKEND
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload

from qurylys.db.models import JobStage
from qurylys.jobs import runner as runner_module
from qurylys.jobs import tasks
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

SYNTHETIC = BACKEND.parent / "datasets" / "synthetic"
EXPECTED_FIELDS = {
    "contract_number",
    "contract_date",
    "customer",
    "contractor",
    "total_amount",
    "currency",
    "completion_deadline",
}


@pytest.fixture(autouse=True)
def real_worker(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """Point the Celery task at the test database and storage; use the default (real) runner."""
    runner_module.set_runner(None)
    monkeypatch.setattr(tasks, "SessionLocal", session_factory)
    monkeypatch.setattr(tasks, "_storage", lambda: storage)


def process(client: TestClient, project_id: str, name: str) -> tuple[str, dict[str, Any], str]:
    data = (SYNTHETIC / f"{name}.pdf").read_bytes()
    r = upload(client, project_id, data, f"{name}.pdf")
    assert r.status_code == 202, r.text
    doc_id, job_id = r.json()["document_id"], r.json()["job_id"]
    # the task function is called directly: no broker, same code path as a Celery worker
    outcome = tasks.process_document(job_id)
    golden = json.loads((SYNTHETIC / f"{name}.json").read_text())
    return doc_id, golden, outcome


def fields_by_name(client: TestClient, doc_id: str) -> dict[str, dict[str, Any]]:
    body = client.get(f"/api/v1/documents/{doc_id}/fields").json()
    assert body["extraction_run_id"]
    return {f["field_name"]: f for f in body["fields"]}


def assert_matches_golden(fields: dict[str, dict[str, Any]], expected: dict[str, Any]) -> None:
    assert set(fields) == EXPECTED_FIELDS
    for name, want in expected.items():
        got = fields[name]["normalized_value"]
        if isinstance(want, dict):
            assert json.loads(got) == want, name
        else:
            assert got == want, name
        assert fields[name]["method"] == "rule"
        assert fields[name]["rule_id"]


@pytest.mark.parametrize("name", ["contract_ru", "contract_kk"])
def test_contract_fields_match_golden_with_evidence(
    client: TestClient, project_id: str, name: str
) -> None:
    doc_id, golden, outcome = process(client, project_id, name)
    assert outcome == "completed"
    fields = fields_by_name(client, doc_id)
    assert_matches_golden(fields, golden["expected"])

    page = golden["pages"][0]
    for f in fields.values():
        assert f["evidence_status"] == "located"
        (ev,) = f["evidence"]
        x0, y0, x1, y1 = ev["bbox"]
        assert 0 <= x0 < x1 <= page["width"] and 0 <= y0 < y1 <= page["height"]
        assert (ev["page_width"], ev["page_height"]) == (page["width"], page["height"])
        assert ev["text_span"] and ev["source"] == "text_layer"
    assert fields["total_amount"]["raw_value"] in fields["total_amount"]["evidence"][0]["text_span"]

    pages = client.get(f"/api/v1/documents/{doc_id}/pages").json()
    assert pages == [
        {
            "page_no": 1,
            "width": page["width"],
            "height": page["height"],
            "rotation": page["rotation"],
            "has_text_layer": True,
            "is_probably_scanned": False,
        }
    ]
    doc = client.get(f"/api/v1/documents/{doc_id}").json()
    assert doc["status"] == "PROCESSED" and doc["page_count"] == 1


def test_job_stages_use_the_stage_enum(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    process(client, project_id, "contract_ru")
    with session_factory() as s:
        stages = set(s.scalars(select(JobStage.stage)))
    assert stages == {"inspect", "text", "extract"}


def test_rotated_page_bboxes_stay_inside_the_page(client: TestClient, project_id: str) -> None:
    doc_id, golden, _ = process(client, project_id, "contract_ru_rotated90")
    fields = fields_by_name(client, doc_id)
    assert_matches_golden(fields, golden["expected"])
    page = client.get(f"/api/v1/documents/{doc_id}/pages").json()[0]
    assert (page["width"], page["height"], page["rotation"]) == (842.0, 595.0, 90)
    for f in fields.values():
        for ev in f["evidence"]:
            x0, y0, x1, y1 = ev["bbox"]
            assert 0 <= x0 < x1 <= page["width"], f["field_name"]
            assert 0 <= y0 < y1 <= page["height"], f["field_name"]


def test_corrupt_pdf_is_rejected_at_upload(client: TestClient, project_id: str) -> None:
    r = upload(client, project_id, (SYNTHETIC / "corrupt.pdf").read_bytes(), "corrupt.pdf")
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "E_CORRUPT_PDF"


def test_scanned_page_goes_through_ocr_or_reports_it_unavailable(
    client: TestClient, project_id: str
) -> None:
    doc_id, golden, outcome = process(client, project_id, "scanned_like")
    assert outcome in {"completed", "partial"}
    jobs = client.get(f"/api/v1/documents/{doc_id}/jobs").json()
    assert jobs[0]["status"] in {"COMPLETED", "PARTIALLY_COMPLETED"}

    page = client.get(f"/api/v1/documents/{doc_id}/pages").json()[0]
    assert page["is_probably_scanned"] is True and page["has_text_layer"] is False

    fields = fields_by_name(client, doc_id)
    assert set(fields) == EXPECTED_FIELDS
    if jobs[0]["status"] == "PARTIALLY_COMPLETED":
        # OCR unavailable (no tesseract/tessdata): values must never be invented
        for f in fields.values():
            assert f["raw_value"] is None and f["normalized_value"] is None
            assert f["current_value"] is None and f["evidence"] == []
            assert f["evidence_status"] == "not_applicable"
        return
    # OCR ran: values must equal the golden OCR expectation, tagged as OCR evidence
    for name, want in golden["expected_ocr"].items():
        got = fields[name]["normalized_value"]
        assert (json.loads(got) if isinstance(want, dict) else got) == want, name
        assert fields[name]["method"] == "ocr" and fields[name]["rule_id"]
        (ev,) = fields[name]["evidence"]
        assert ev["source"] == "ocr"


def test_reprocess_end_to_end_keeps_old_run(client: TestClient, project_id: str) -> None:
    doc_id, _, _ = process(client, project_id, "contract_ru")
    first_run = client.get(f"/api/v1/documents/{doc_id}/fields").json()["extraction_run_id"]
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess")
    assert r.status_code == 202
    assert tasks.process_document(r.json()["id"]) == "completed"
    second = client.get(f"/api/v1/documents/{doc_id}/fields").json()
    assert second["extraction_run_id"] != first_run
    old = client.get(f"/api/v1/documents/{doc_id}/fields?run_id={first_run}").json()
    assert len(old["fields"]) == len(second["fields"]) == len(EXPECTED_FIELDS)
