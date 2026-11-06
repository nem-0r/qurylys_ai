"""Carry-forward of a partial BoQ is page-aware: only findings that depend on unread pages
(or on completeness, or on an unknown reason) are carried; the rest is re-checked."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from test_b1_validation_incomplete import ARITH, _reprocess, _setup
from test_findings_api import by_rule, findings, validate

from qurylys.core.table_coverage import build_coverage
from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner
from qurylys.jobs.runner import PipelineOutput
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration

CAP_LEGACY = (
    "limit_exceeded: table_page_cap: only the first 4 of 5 pages were scanned for tables "
    "(1 skipped; limit 4, configurable via QURYLYS_TABLE_MAX_PAGES)"
)
SCANNED_LEGACY = (
    "unsupported: scanned page(s) [1] not read for tables (OCR table geometry is not "
    "supported); the BoQ is incomplete"
)


class PartialRunner:
    """Real pipeline; the BoQ rows are gone (so nothing is reproduced) and tables is partial.

    `unread` is the structured field (None = absent, like a run persisted before it existed)."""

    def __init__(self, message: str, unread: list[int] | None) -> None:
        self.message = message
        self.unread = unread

    def run(self, pdf_path: Path, methods: object = None) -> PipelineOutput:
        out = PymupdfPipelineRunner().run(pdf_path)
        return replace(
            out,
            boq_lines=(),
            stage_errors={"tables": self.message},
            tables_coverage=None if self.unread is None else build_coverage(self.unread),
        )


def _rule_of(sf: sessionmaker[Session], finding_id: str, rule_id: str) -> None:
    with sf.begin() as s:
        s.execute(
            text("UPDATE validation_finding SET rule_id = :r WHERE id = :i"),
            {"r": rule_id, "i": finding_id},
        )


def _run(
    client: TestClient,
    project_id: str,
    sf: sessionmaker[Session],
    storage: LocalStorage,
    runner: PartialRunner,
    rule_id: str = ARITH,
) -> tuple[str, dict[str, object], list[dict[str, object]]]:
    boq_id = _setup(client, project_id, sf, storage)
    (old,) = by_rule(findings(client, project_id), ARITH)
    if rule_id != ARITH:
        _rule_of(sf, old["id"], rule_id)
    _reprocess(client, boq_id, sf, storage, runner)
    validate(client, project_id)
    return boq_id, old, by_rule(findings(client, project_id), rule_id)


def _status(client: TestClient, finding_id: object) -> str:
    return str(client.get(f"/api/v1/findings/{finding_id}").json()["status"])


def test_structured_coverage_is_stored_in_the_attempt_error(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    boq_id, _, _ = _run(
        client, project_id, session_factory, storage, PartialRunner("tables stage partial", [5, 6])
    )
    with session_factory() as s:
        (err,) = s.execute(
            text(
                "SELECT a.error FROM job_attempt a JOIN processing_job j ON j.id = a.job_id "
                "WHERE j.document_id = :d ORDER BY a.started_at DESC LIMIT 1"
            ),
            {"d": boq_id},
        ).one()
    assert err["tables"] == "tables stage partial"
    assert err["_tables_coverage"] == {"unread_ranges": [[5, 6]]}


def test_line_finding_on_a_read_page_is_rechecked_and_auto_resolves(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    runner = PartialRunner("RuntimeError: any text, ignored when structured", [5])
    _, old, carried = _run(client, project_id, session_factory, storage, runner)
    assert carried == []
    assert _status(client, old["id"]) == "resolved_by_correction"


def test_line_finding_on_an_unread_page_is_carried(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    runner = PartialRunner("tables partial", [1, 2])
    _, old, (carried,) = _run(client, project_id, session_factory, storage, runner)
    assert carried["details"]["not_rechecked"] is True
    assert _status(client, old["id"]) == "open"


def test_document_level_finding_is_carried_even_if_its_line_is_on_a_read_page(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    runner = PartialRunner("tables partial", [5])
    _, old, (carried,) = _run(
        client, project_id, session_factory, storage, runner, rule_id="boq.sum_total.v1"
    )
    assert carried["details"]["not_rechecked"] is True
    assert _status(client, old["id"]) == "open"


def test_unknown_reason_carries_everything(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    runner = PartialRunner("RuntimeError: extractor crashed", None)  # no field, unparseable text
    _, old, (carried,) = _run(client, project_id, session_factory, storage, runner)
    assert carried["details"]["not_rechecked"] is True
    assert _status(client, old["id"]) == "open"


def test_malformed_structured_field_is_unknown_not_empty(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    class Bad(PartialRunner):
        def run(self, pdf_path: Path, methods: object = None) -> PipelineOutput:
            return replace(super().run(pdf_path), tables_coverage={"unread_ranges": "oops"})

    _, _old, (carried,) = _run(
        client, project_id, session_factory, storage, Bad("tables partial", [5])
    )
    assert carried["details"]["not_rechecked"] is True


def test_legacy_run_without_structured_field_uses_the_message_fallback(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    # old run: only the human message exists; page 5 is unread, the finding is on page 1
    _, old, carried = _run(
        client, project_id, session_factory, storage, PartialRunner(CAP_LEGACY, None)
    )
    assert carried == []
    assert _status(client, old["id"]) == "resolved_by_correction"


def test_legacy_fallback_still_carries_findings_on_unread_scanned_pages(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    _, old, (carried,) = _run(
        client, project_id, session_factory, storage, PartialRunner(SCANNED_LEGACY, None)
    )
    assert carried["details"]["not_rechecked"] is True
    assert _status(client, old["id"]) == "open"
