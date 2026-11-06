# ruff: noqa: F811
"""B3 #20: a review session that crashed inside a node is resumable and the decision that was
already committed is applied exactly once (idempotent replay)."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_boq_pipeline import process_boq
from test_findings_api import process_contract
from test_review_graph_integration import conninfo, new_runtime, resume, review_client  # noqa: F401

from qurylys.agents.review_graph import ReviewRuntime, SqlReviewBackend
from qurylys.db.models import FindingEvent
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


class CrashAfterCommit(SqlReviewBackend):
    """The decision is committed to the business tables, then the process 'dies' before the
    graph can checkpoint the node result."""

    crashes_left = 1

    def apply_decision(
        self, project_id: str, finding: dict[str, Any], decision: dict[str, Any]
    ) -> dict[str, Any]:
        result = super().apply_decision(project_id, finding, decision)
        if CrashAfterCommit.crashes_left > 0:
            CrashAfterCommit.crashes_left -= 1
            raise RuntimeError("worker died after commit")
        return result


@pytest.fixture
def crashing_runtime(
    conninfo: str, session_factory: sessionmaker[Session]
) -> Iterator[ReviewRuntime]:
    CrashAfterCommit.crashes_left = 1
    rt = new_runtime(conninfo, session_factory, CrashAfterCommit)
    yield rt
    rt.close()


def _setup(client: TestClient, pid: str, sf: sessionmaker[Session], storage: LocalStorage) -> None:
    process_contract(client, pid, sf, storage, "contract_ru")
    process_boq(client, pid, sf, storage, "boq_ru_arith_error")


def test_stalled_session_is_recoverable_and_decision_applied_once(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, crashing_runtime: ReviewRuntime,
) -> None:  # fmt: skip
    _setup(client, project_id, session_factory, storage)
    rc = review_client(crashing_runtime, session_factory)
    started = rc.post(f"/api/v1/projects/{project_id}/reviews").json()
    sid, first = started["session_id"], started["pending"]["finding"]

    r = resume(rc, sid, first["id"], "dismiss", comment="округление")
    # the crash is reported as a stalled, resumable session - not an opaque 500
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "stalled" and r.json()["resumable"] is True
    assert rc.get(f"/api/v1/reviews/{sid}").json()["resumable"] is True

    rec = rc.post(f"/api/v1/reviews/{sid}/recover")
    assert rec.status_code == 200, rec.text
    body = rec.json()
    assert body["status"] == "pending_decision" and body["resumable"] is False
    assert [d["outcome"] for d in body["history"]] == ["applied"]  # not 'rejected'
    assert body["pending"]["finding"]["id"] != first["id"]

    with session_factory() as db:
        events = db.scalars(
            select(FindingEvent).where(
                FindingEvent.finding_id == first["id"], FindingEvent.to_status == "dismissed"
            )
        ).all()
        assert len(events) == 1  # applied exactly once


def test_recover_is_refused_for_sessions_that_are_not_stalled(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, conninfo: str,
) -> None:  # fmt: skip
    _setup(client, project_id, session_factory, storage)
    rt = new_runtime(conninfo, session_factory)
    try:
        rc = review_client(rt, session_factory)
        sid = rc.post(f"/api/v1/projects/{project_id}/reviews").json()["session_id"]
        r = rc.post(f"/api/v1/reviews/{sid}/recover")
        assert r.status_code == 409 and r.json()["type"].endswith("/not-stalled")
        assert (
            rc.post("/api/v1/reviews/00000000-0000-4000-8000-000000000000/recover").status_code
            == 404
        )
    finally:
        rt.close()
