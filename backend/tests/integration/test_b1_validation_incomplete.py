"""Finding #3: an incomplete reprocess must not auto-close findings as 'corrected'."""

from __future__ import annotations

import uuid
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from test_boq_pipeline import process_boq
from test_findings_api import by_rule, findings, process_contract, validate

from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner
from qurylys.jobs.runner import PipelineOutput
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

ARITH = "boq.line_arithmetic.v1"


class LostTablesRunner:
    """The real pipeline, but table extraction 'failed': no BoQ rows and a tables stage error."""

    def run(self, pdf_path: Path, methods: object = None) -> PipelineOutput:
        out = PymupdfPipelineRunner().run(pdf_path)
        return replace(
            out, boq_lines=(), stage_errors={"tables": "RuntimeError: extractor crashed"}
        )


def _reprocess(
    client: TestClient,
    doc_id: str,
    sf: sessionmaker[Session],
    storage: LocalStorage,
    runner: object,
) -> None:
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess")
    assert r.status_code == 202, r.text
    run_job(uuid.UUID(r.json()["id"]), session_factory=sf, storage=storage, runner=runner)  # type: ignore[arg-type]


def _setup(
    client: TestClient, project_id: str, sf: sessionmaker[Session], storage: LocalStorage
) -> str:
    process_contract(client, project_id, sf, storage, "contract_ru")
    boq_id, _ = process_boq(client, project_id, sf, storage, "boq_ru_arith_error")
    validate(client, project_id)
    (f,) = by_rule(findings(client, project_id), ARITH)
    assert f["status"] == "open"
    return boq_id


def test_partial_reprocess_keeps_the_finding_open_and_reports_incomplete_input(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    boq_id = _setup(client, project_id, session_factory, storage)
    (old,) = by_rule(findings(client, project_id), ARITH)
    _reprocess(client, boq_id, session_factory, storage, LostTablesRunner())

    run = validate(client, project_id)

    # not reproduced because the input is missing: that is not "resolved by correction"
    assert client.get(f"/api/v1/findings/{old['id']}").json()["status"] == "open"
    (carried,) = by_rule(findings(client, project_id), ARITH)  # still visible in the latest run
    assert carried["status"] == "open" and carried["id"] != old["id"]
    assert carried["details"]["not_rechecked"] is True
    assert carried["affected_boq_line_ids"] == old["affected_boq_line_ids"]
    (inc,) = run["counts"]["incomplete_inputs"]
    assert inc["document_id"] == boq_id and "tables" in inc["stages"]


def test_confirmed_status_survives_an_incomplete_reprocess(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    boq_id = _setup(client, project_id, session_factory, storage)
    (old,) = by_rule(findings(client, project_id), ARITH)
    r = client.patch(
        f"/api/v1/findings/{old['id']}", json={"status": "confirmed", "expected_version": 1}
    )
    assert r.status_code == 200, r.text
    _reprocess(client, boq_id, session_factory, storage, LostTablesRunner())
    validate(client, project_id)
    (carried,) = by_rule(findings(client, project_id), ARITH)
    assert carried["status"] == "confirmed"


def test_complete_data_still_auto_resolves_after_incomplete_gap_is_repaired(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """A later complete reprocess of the same file reproduces the finding (it is real)."""
    boq_id = _setup(client, project_id, session_factory, storage)
    _reprocess(client, boq_id, session_factory, storage, LostTablesRunner())
    validate(client, project_id)
    _reprocess(client, boq_id, session_factory, storage, PymupdfPipelineRunner())
    run = validate(client, project_id)
    assert not run["counts"].get("incomplete_inputs")
    (again,) = by_rule(findings(client, project_id), ARITH)
    assert "not_rechecked" not in again["details"]


class NoLinesRunner:
    """Complete run (no stage errors) whose table yields no rows: the old finding is gone."""

    def run(self, pdf_path: Path, methods: object = None) -> PipelineOutput:
        out = PymupdfPipelineRunner().run(pdf_path)
        return replace(out, boq_lines=(), stage_errors={})


def test_partial_other_document_does_not_freeze_findings_of_a_complete_document(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    """Carry-forward is scoped per document: B being partial must not keep A's stale finding."""
    a_id = _setup(client, project_id, session_factory, storage)
    (old,) = by_rule(findings(client, project_id), ARITH)
    b_id, _ = process_boq(client, project_id, session_factory, storage, "boq_ru_grid")
    _reprocess(client, b_id, session_factory, storage, LostTablesRunner())  # B incomplete
    _reprocess(client, a_id, session_factory, storage, NoLinesRunner())  # A complete, no rows

    run = validate(client, project_id)

    (inc,) = run["counts"]["incomplete_inputs"]
    assert inc["document_id"] == b_id
    assert by_rule(findings(client, project_id), ARITH) == []
    assert client.get(f"/api/v1/findings/{old['id']}").json()["status"] == "resolved_by_correction"


class PartialTablesRunner:
    """The real pipeline with all BoQ rows, but reported as partial (a tables stage error)."""

    def run(self, pdf_path: Path, methods: object = None) -> PipelineOutput:
        out = PymupdfPipelineRunner().run(pdf_path)
        return replace(out, stage_errors={"tables": "RuntimeError: page cap reached"})


def test_rule_fix_on_unchanged_partial_input_resolves_instead_of_carrying(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boq_id = _setup(client, project_id, session_factory, storage)
    _reprocess(client, boq_id, session_factory, storage, PartialTablesRunner())
    run = validate(client, project_id)
    assert run["counts"]["incomplete_inputs"]  # the document is partial
    (fresh,) = by_rule(findings(client, project_id), ARITH)
    assert "not_rechecked" not in fresh["details"]  # produced on this input, not carried

    # the rule is corrected; the extraction run is the same one, so nothing is unverifiable
    from qurylys.validation import rules

    monkeypatch.setattr(rules, "_line_arithmetic", lambda *a, **k: None)
    validate(client, project_id)

    assert not by_rule(findings(client, project_id), ARITH)
    assert (
        client.get(f"/api/v1/findings/{fresh['id']}").json()["status"] == "resolved_by_correction"
    )


def test_carried_finding_stays_carried_while_its_input_is_still_missing(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    boq_id = _setup(client, project_id, session_factory, storage)
    _reprocess(client, boq_id, session_factory, storage, LostTablesRunner())
    validate(client, project_id)
    validate(client, project_id)  # same (partial) input again: still not re-checkable

    (carried,) = by_rule(findings(client, project_id), ARITH)
    assert carried["details"]["not_rechecked"] is True and carried["status"] == "open"
    # it remembers the extraction run its rule last evaluated (the one before the reprocess)
    assert carried["details"]["input_run"]
