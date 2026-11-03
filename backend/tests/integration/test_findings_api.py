"""Validate a project (contract + BoQ), read findings, change status, re-run."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload
from test_boq_pipeline import process_boq

from qurylys.db.models import FindingBoqLine, FindingEvent, FindingField, ValidationFinding
from qurylys.jobs.runner import FieldOutput, PageOutput, PipelineOutput
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def validate(client: TestClient, project_id: str) -> dict[str, Any]:
    r = client.post(f"/api/v1/projects/{project_id}/validate")
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def findings(client: TestClient, project_id: str, query: str = "") -> dict[str, Any]:
    r = client.get(f"/api/v1/projects/{project_id}/findings?{query}")
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def by_rule(page: dict[str, Any], rule_id: str) -> list[dict[str, Any]]:
    return [f for f in page["items"] if f["rule_id"] == rule_id]


def patch(
    client: TestClient, fid: str, status: str, version: int, comment: str | None = None
) -> Any:
    return client.patch(
        f"/api/v1/findings/{fid}",
        json={"status": status, "expected_version": version, "comment": comment},
    )


@pytest.fixture
def sf_storage(
    session_factory: sessionmaker[Session], storage: LocalStorage
) -> tuple[sessionmaker[Session], LocalStorage]:
    return session_factory, storage


def process_contract(
    client: TestClient, project_id: str, sf: sessionmaker[Session], storage: LocalStorage, name: str
) -> str:
    doc_id, _ = process_boq(client, project_id, sf, storage, name, doc_type="contract")
    return doc_id


# ------------------------------------------------------------------ contract + BoQ


def test_consistent_contract_and_boq_produce_only_an_info_finding(
    client: TestClient, project_id: str, sf_storage: tuple[sessionmaker[Session], LocalStorage]
) -> None:
    sf, storage = sf_storage
    process_contract(client, project_id, sf, storage, "contract_ru_boq")
    boq_id, _ = process_boq(client, project_id, sf, storage, "boq_ru_grid")
    run = validate(client, project_id)
    assert run["status"] == "completed" and run["rules_version"]
    page = findings(client, project_id)
    assert {f["severity"] for f in page["items"]} == {"info"}
    (cmp_,) = by_rule(page, "compare.contract_boq_total.v1")
    assert cmp_["category"] == "document_inconsistency" and "согласуется" in cmp_["explanation"]
    assert Decimal(cmp_["actual"]) == Decimal("1120000.00")
    assert cmp_["details"]["vat_decision"] == "single" and cmp_["status"] == "open"
    docs = {e["document_id"] for e in cmp_["evidence"]}
    assert len(docs) == 2 and boq_id in docs  # contract total and BoQ total rows
    assert all(len(e["bbox"]) == 4 and e["page_width"] for e in cmp_["evidence"])
    assert cmp_["affected_field_ids"] and cmp_["affected_boq_line_ids"]
    assert page["counts"]["total"] == len(page["items"])
    assert page["run"]["id"] == run["id"]


def test_arithmetic_error_and_unexplained_difference(
    client: TestClient, project_id: str, sf_storage: tuple[sessionmaker[Session], LocalStorage]
) -> None:
    sf, storage = sf_storage
    process_contract(client, project_id, sf, storage, "contract_ru")  # 1 250 000, 2025-03-15
    process_boq(client, project_id, sf, storage, "boq_ru_arith_error")
    validate(client, project_id)
    page = findings(client, project_id)

    (arith,) = by_rule(page, "boq.line_arithmetic.v1")
    assert arith["category"] == "arithmetic_mismatch" and arith["severity"] == "error"
    assert Decimal(arith["expected"]) == Decimal("300000.00")
    assert Decimal(arith["actual"]) == Decimal("330000.00")
    assert arith["details"]["difference"] == "-30000.00"
    assert arith["affected_fields"] == ["quantity", "unit_price", "line_total"]
    assert {e["label"] for e in arith["evidence"]} == {"quantity", "unit_price", "line_total"}
    assert "300 000,00" in arith["explanation"] and "330 000,00" in arith["explanation"]

    (cmp_,) = by_rule(page, "compare.contract_boq_total.v1")
    assert (cmp_["category"], cmp_["severity"]) == ("requires_review", "warning")
    assert "Требуется экспертная проверка" in cmp_["explanation"]

    # the lines sum matches the stated total, so no sum finding
    assert not by_rule(page, "boq.sum_total.v1")
    counts = page["counts"]
    assert counts["by_category"]["arithmetic_mismatch"] == 1
    assert counts["by_severity"]["error"] == 1 and counts["by_status"] == {"open": counts["total"]}


def test_filters_pagination_and_counts_are_run_wide(
    client: TestClient, project_id: str, sf_storage: tuple[sessionmaker[Session], LocalStorage]
) -> None:
    sf, storage = sf_storage
    process_contract(client, project_id, sf, storage, "contract_ru")
    process_boq(client, project_id, sf, storage, "boq_ru_arith_error")
    validate(client, project_id)
    everything = findings(client, project_id)
    total = everything["counts"]["total"]
    assert total >= 2

    page1 = findings(client, project_id, "limit=1")
    assert len(page1["items"]) == 1 and page1["next_cursor"]
    page2 = findings(client, project_id, f"limit=1&cursor={page1['next_cursor']}")
    assert page2["items"][0]["id"] != page1["items"][0]["id"]
    assert page1["counts"] == everything["counts"] == page2["counts"]

    errors = findings(client, project_id, "severity=error")
    assert [f["rule_id"] for f in errors["items"]] == ["boq.line_arithmetic.v1"]
    assert errors["counts"]["total"] == total  # facets stay stable while filtering
    assert findings(client, project_id, "category=requires_review")["items"]
    assert findings(client, project_id, "status=dismissed")["items"] == []
    assert client.get(f"/api/v1/projects/{project_id}/findings?cursor=junk").status_code == 400


def test_empty_project_and_unknown_project(client: TestClient, project_id: str) -> None:
    empty = findings(client, project_id)
    assert empty["items"] == [] and empty["run"] is None and empty["counts"]["total"] == 0
    run = validate(client, project_id)  # no documents: completed, nothing to say
    assert run["status"] == "completed" and run["counts"]["total"] == 0
    assert client.post(f"/api/v1/projects/{uuid.uuid4()}/validate").status_code == 404
    assert client.get(f"/api/v1/projects/{uuid.uuid4()}/findings").status_code == 404


def test_boq_without_lines_is_a_single_missing_finding(
    client: TestClient, project_id: str, sf_storage: tuple[sessionmaker[Session], LocalStorage]
) -> None:
    sf, storage = sf_storage
    process_boq(client, project_id, sf, storage, "contract_ru", doc_type="boq")  # no table
    validate(client, project_id)
    page = findings(client, project_id)
    assert [(f["rule_id"], f["category"]) for f in page["items"]] == [
        ("boq.no_lines.v1", "missing")
    ]


# ------------------------------------------------------------------ status workflow


def test_patch_status_history_and_optimistic_concurrency(
    client: TestClient,
    project_id: str,
    sf_storage: tuple[sessionmaker[Session], LocalStorage],
    session_factory: sessionmaker[Session],
) -> None:
    sf, storage = sf_storage
    process_boq(client, project_id, sf, storage, "boq_ru_arith_error")
    validate(client, project_id)
    f = by_rule(findings(client, project_id), "boq.line_arithmetic.v1")[0]
    fid = f["id"]
    assert f["version"] == 1

    ok = patch(client, fid, "confirmed", 1, "проверено по смете")
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["status"] == "confirmed" and body["version"] == 2

    stale = patch(client, fid, "dismissed", 1)  # the client still holds version 1
    assert stale.status_code == 409 and stale.json()["current_version"] == 2
    assert stale.headers["content-type"].startswith("application/problem+json")

    again = patch(client, fid, "dismissed", 2, "ошибка округления в смете")
    assert again.status_code == 200
    same = patch(client, fid, "dismissed", 3)
    assert same.status_code == 409  # illegal transition: already dismissed
    sysonly = client.patch(
        f"/api/v1/findings/{fid}", json={"status": "resolved_by_correction", "expected_version": 3}
    )
    assert sysonly.status_code == 422
    assert patch(client, str(uuid.uuid4()), "open", 1).status_code == 404

    hist = client.get(f"/api/v1/findings/{fid}").json()
    assert [(e["event_type"], e["from_status"], e["to_status"]) for e in hist["events"]] == [
        ("created", None, "open"),
        ("status_changed", "open", "confirmed"),
        ("status_changed", "confirmed", "dismissed"),
    ]
    assert [e["comment"] for e in hist["events"]][1:] == [
        "проверено по смете",
        "ошибка округления в смете",
    ]
    assert hist["events"][0]["actor"] == "system" and hist["events"][1]["actor"] == "local"
    assert [e["seq"] for e in hist["events"]] == [1, 2, 3]
    assert findings(client, project_id, "status=dismissed")["items"][0]["id"] == fid

    with session_factory() as s, pytest.raises(DBAPIError):
        s.execute(text("UPDATE finding_event SET comment = 'edited'"))  # append-only trigger


def test_rerun_is_idempotent_and_dismissed_stays_dismissed(
    client: TestClient,
    project_id: str,
    sf_storage: tuple[sessionmaker[Session], LocalStorage],
    session_factory: sessionmaker[Session],
) -> None:
    sf, storage = sf_storage
    process_contract(client, project_id, sf, storage, "contract_ru")
    process_boq(client, project_id, sf, storage, "boq_ru_arith_error")
    first_run = validate(client, project_id)
    first = findings(client, project_id)
    arith = by_rule(first, "boq.line_arithmetic.v1")[0]
    assert patch(client, arith["id"], "dismissed", 1, "принято").status_code == 200

    second_run = validate(client, project_id)
    second = findings(client, project_id)
    assert second_run["id"] != first_run["id"]
    assert second["counts"]["total"] == first["counts"]["total"]  # AC-05.5
    assert sorted(f["subject_key"] for f in second["items"]) == sorted(
        f["subject_key"] for f in first["items"]
    )
    carried = by_rule(second, "boq.line_arithmetic.v1")[0]
    assert carried["status"] == "dismissed" and carried["id"] != arith["id"]  # AC-05.7
    assert carried["previous_finding_id"] == arith["id"]
    hist = client.get(f"/api/v1/findings/{carried['id']}").json()
    assert [e["event_type"] for e in hist["events"]] == ["created", "carried_over"]

    # the previous run's finding keeps its own history and is now read-only
    assert client.get(f"/api/v1/findings/{arith['id']}").json()["status"] == "dismissed"
    stale = patch(client, arith["id"], "open", 2)
    assert stale.status_code == 409 and "superseded" in stale.json()["type"]
    other = by_rule(second, "compare.contract_boq_total.v1")[0]
    assert other["status"] == "open"
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(FindingBoqLine)) >= 2
        assert s.scalar(select(func.count()).select_from(FindingField)) >= 1
        assert (
            s.scalar(select(func.count()).select_from(ValidationFinding))
            == 2 * first["counts"]["total"]
        )


# ------------------------------------------------------------------ homoglyph / corrections


def homoglyph_output() -> PipelineOutput:
    return PipelineOutput(
        pages=(PageOutput(1, Decimal("595.00"), Decimal("842.00"), 0, True, 5),),
        fields=(
            FieldOutput(
                field_name="contract_number", value_type="string",
                raw_value="15/CMP-2025", normalized_value="15/CMP-2025",
            ),
            FieldOutput(
                field_name="total_amount", value_type="decimal", raw_value="1 000,00",
                normalized_value="1000.0000", normalized_decimal=Decimal("1000"),
            ),
        ),
        pipeline_version="test-1",
        doc_type="contract",
        stage_timings={"extract": 1},
    )  # fmt: skip


def test_homoglyph_finding_then_correction_resolves_it(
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
        runner=StubRunner(homoglyph_output()),
    )
    validate(client, project_id)
    (f,) = by_rule(findings(client, project_id), "contract.number_homoglyph.v1")
    assert (f["category"], f["severity"]) == ("requires_review", "warning")
    assert f["details"]["raw"] == "15/CMP-2025" and f["details"]["candidate"] == "15/СМР-2025"
    assert f["affected_field_ids"]

    fields = {
        x["field_name"]: x
        for x in client.get(f"/api/v1/documents/{doc_id}/fields").json()["fields"]
    }
    # the raw value is untouched by the extractor
    assert fields["contract_number"]["raw_value"] == "15/CMP-2025"
    rv = client.post(
        f"/api/v1/documents/{doc_id}/fields/{fields['contract_number']['id']}/reviews",
        json={
            "action": "correct",
            "value": "15/СМР-2025",
            "reason_code": "ocr_error",
            "expected_seq": 0,
        },
    )
    assert rv.status_code == 201, rv.text

    validate(client, project_id)
    assert by_rule(findings(client, project_id), "contract.number_homoglyph.v1") == []
    old = client.get(f"/api/v1/findings/{f['id']}").json()  # AC-04.7: history is kept
    assert old["status"] == "resolved_by_correction"
    assert [e["event_type"] for e in old["events"]] == ["created", "auto_resolved"]
    assert old["events"][1]["actor"] == "system"
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(FindingEvent)) == 2
