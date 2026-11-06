"""A committed correction must replay using the same canonical review contract."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from test_boq_pipeline import process_boq
from test_findings_api import process_contract, validate

from qurylys.agents.review_graph import SqlReviewBackend
from qurylys.db.models import ExtractedField, FieldReview, FindingEvent
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def setup_correction(
    client: TestClient,
    pid: str,
    sf: sessionmaker[Session],
    storage: LocalStorage,
) -> tuple[SqlReviewBackend, dict[str, Any], str]:
    process_contract(client, pid, sf, storage, "contract_ru")
    process_boq(client, pid, sf, storage, "boq_ru_grid")
    validate(client, pid)
    backend = SqlReviewBackend(sf)
    finding = next(
        f
        for f in backend.review_queue(pid, frozenset({"warning", "info", "error"}))
        if f["rule_id"] == "compare.contract_boq_total.v1"
    )
    with sf() as s:
        field_id = s.scalar(
            select(ExtractedField.id).where(
                ExtractedField.id.in_([uuid.UUID(fid) for fid in finding["field_ids"]]),
                ExtractedField.field_name == "total_amount",
            )
        )
        assert field_id is not None
    return backend, finding, str(field_id)


@pytest.mark.parametrize("raw", ["1 234,50", "1e3"])
def test_canonical_decimal_correction_replay_is_applied_once(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    raw: str,
) -> None:
    backend, finding, field_id = setup_correction(client, project_id, session_factory, storage)
    decision = {
        "decision": "correct",
        "field_id": field_id,
        "corrected_value": raw,
        "expected_field_seq": 0,
        "expected_version": finding["version"],
        "reviewer": "ann",
        "comment": "fix",
    }
    assert backend.apply_decision(project_id, finding, decision)["outcome"] == "applied"
    assert backend.apply_decision(project_id, finding, decision)["outcome"] == "applied"
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(FieldReview)) == 1
        assert (
            s.scalar(
                select(func.count())
                .select_from(FindingEvent)
                .where(
                    FindingEvent.finding_id == uuid.UUID(finding["id"]),
                    FindingEvent.event_type == "comment",
                )
            )
            == 1
        )


def test_different_comment_suffix_is_not_a_replay_of_the_committed_correction(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    backend, finding, field_id = setup_correction(client, project_id, session_factory, storage)
    decision = {
        "decision": "correct",
        "field_id": field_id,
        "corrected_value": "1234.50",
        "expected_field_seq": 0,
        "expected_version": finding["version"],
        "reviewer": "ann",
        "comment": "prefix: suffix",
    }
    assert backend.apply_decision(project_id, finding, decision)["outcome"] == "applied"
    replay = backend.apply_decision(project_id, finding, {**decision, "comment": "suffix"})
    assert replay["outcome"] == "rejected" and replay["problem"]["status"] == 409
