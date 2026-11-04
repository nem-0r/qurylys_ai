"""Deterministic two-session regressions for validation / review consistency.

Interleavings are forced with events (a pause hook inside one session's transaction) and a
condition poll on ``pg_locks`` - never a fixed sleep.
"""

# ruff: noqa: F811  (imported pytest fixtures are re-declared as test parameters)
from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from test_review_graph_integration import (  # noqa: F401  (fixtures)
    conninfo,
    homoglyph_project,
    resume,
    review_client,
    runtime,
)

from qurylys.agents.review_graph import ReviewRuntime
from qurylys.api.errors import ApiProblem
from qurylys.db.models import ExtractedField, FieldReview, ValidationFinding
from qurylys.documents import review as review_service
from qurylys.storage import LocalStorage
from qurylys.validation import service

pytestmark = pytest.mark.integration


def _blocked_on_lock(engine: Engine) -> bool:
    with engine.connect() as c:
        n = c.execute(
            text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")
        ).scalar_one()
    return int(n) > 0


def _wait(cond: Callable[[], bool], what: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, f"timeout waiting for {what}"
        threading.Event().wait(0.02)


def _latest_finding(sf: sessionmaker[Session], pid: str, rule: str) -> ValidationFinding:
    with sf() as s:
        run = service.latest_run(s, uuid.UUID(pid))
        assert run is not None
        f = s.scalars(
            select(ValidationFinding).where(
                ValidationFinding.validation_run_id == run.id, ValidationFinding.rule_id == rule
            )
        ).one()
        return f


class _Pause:
    """Pause the thread that reaches a hook until the test releases it."""

    def __init__(self) -> None:
        self.reached = threading.Event()
        self.release = threading.Event()

    def hit(self) -> None:
        self.reached.set()
        assert self.release.wait(30), "pause never released"


@pytest.fixture
def seeded(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> tuple[str, uuid.UUID]:
    """Project with one validation run whose homoglyph finding is dismissed (version 2)."""
    homoglyph_project(client, project_id, session_factory, storage)
    with session_factory() as s:
        service.run_validation(s, uuid.UUID(project_id))
    f = _latest_finding(session_factory, project_id, "contract.number_homoglyph.v1")
    with session_factory() as s:
        service.update_finding_status(
            s, f.id, status="dismissed", comment=None, expected_version=1, actor="ann"
        )
    return project_id, f.id


# ---------------------------------------------------------------- 1. PATCH vs validation


def test_patch_during_validation_is_409_not_lost(
    seeded: tuple[str, uuid.UUID], session_factory: sessionmaker[Session], engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Validation holds the lock past _persist; a PATCH of the OLD finding must not return 200
    while the new latest finding silently keeps the old status."""
    pid, old_id = seeded
    pause = _Pause()
    orig = service._persist

    def paused(*a: Any, **k: Any) -> Any:
        out = orig(*a, **k)
        pause.hit()
        return out

    monkeypatch.setattr(service, "_persist", paused)
    outcome: dict[str, Any] = {}

    def validate() -> None:
        with session_factory() as s:
            service.run_validation(s, uuid.UUID(pid))

    def patch() -> None:
        with session_factory() as s:
            try:
                service.update_finding_status(
                    s, old_id, status="confirmed", comment=None, expected_version=2, actor="bob"
                )
                outcome["status"] = 200
            except ApiProblem as exc:
                outcome["status"] = exc.status

    ta = threading.Thread(target=validate)
    ta.start()
    assert pause.reached.wait(30)
    tb = threading.Thread(target=patch)
    tb.start()
    _wait(lambda: "status" in outcome or _blocked_on_lock(engine), "PATCH done or lock-blocked")
    pause.release.set()
    ta.join(30)
    tb.join(30)

    latest = _latest_finding(session_factory, pid, "contract.number_homoglyph.v1")
    assert latest.id != old_id
    if outcome["status"] == 200:  # review preceded validation: must be carried forward
        assert latest.status == "confirmed"
    else:
        assert outcome["status"] == 409 and latest.status == "dismissed"
    assert outcome["status"] == 409  # here validation took the lock first


def test_validation_waits_for_inflight_patch_and_carries_it_forward(
    seeded: tuple[str, uuid.UUID], session_factory: sessionmaker[Session], engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    pid, old_id = seeded
    pause = _Pause()
    orig = service.add_event

    def paused(session: Session, *a: Any, **k: Any) -> Any:
        out = orig(session, *a, **k)
        if a[2] == "status_changed":
            pause.hit()
        return out

    monkeypatch.setattr(service, "add_event", paused)
    outcome: dict[str, Any] = {}

    def patch() -> None:
        with session_factory() as s:
            service.update_finding_status(
                s, old_id, status="confirmed", comment=None, expected_version=2, actor="bob"
            )
            outcome["patched"] = True

    def validate() -> None:
        with session_factory() as s:
            service.run_validation(s, uuid.UUID(pid))
            outcome["validated"] = True

    tb = threading.Thread(target=patch)
    tb.start()
    assert pause.reached.wait(30)
    ta = threading.Thread(target=validate)
    ta.start()
    _wait(lambda: "validated" in outcome or _blocked_on_lock(engine), "validation blocked")
    pause.release.set()
    ta.join(30)
    tb.join(30)
    assert outcome == {"patched": True, "validated": True}
    assert (
        _latest_finding(session_factory, pid, "contract.number_homoglyph.v1").status == "confirmed"
    )


# ---------------------------------------------------------------- 2. stale field sequence


def test_correction_with_stale_field_seq_is_409(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, runtime: ReviewRuntime,
) -> None:  # fmt: skip
    homoglyph_project(client, project_id, session_factory, storage)
    rc = review_client(runtime, session_factory)
    s = rc.post(f"/api/v1/projects/{project_id}/reviews").json()
    sid, pend = s["session_id"], s["pending"]
    fid = pend["finding"]["id"]
    xid = pend["finding"]["field_ids"][0]
    seen_seq = pend["finding"]["field_seqs"][xid]
    assert seen_seq == 0

    with session_factory() as db:  # another reviewer corrects the same field meanwhile
        field = db.get(ExtractedField, uuid.UUID(xid))
        assert field is not None
        run_doc = db.execute(
            text("SELECT document_id FROM extraction_run WHERE id = :i"),
            {"i": field.extraction_run_id},
        ).scalar_one()
        review_service.add_review(
            db, field, run_doc, action="correct", value="77/СМР-2025", reason_code="wrong_value",
            comment=None, reviewer="carol", expected_seq=0,
        )  # fmt: skip

    missing = resume(rc, sid, fid, "correct", corrected_value="15/СМР-2025")
    assert missing.status_code == 422
    stale = resume(
        rc, sid, fid, "correct", corrected_value="15/СМР-2025", expected_field_seq=seen_seq
    )
    assert stale.status_code == 409, stale.text
    with session_factory() as db:
        seqs = db.scalars(select(FieldReview.seq).order_by(FieldReview.seq)).all()
        assert list(seqs) == [1]  # nothing was overwritten


# ---------------------------------------------------------------- 3. superseded finding


def test_correction_of_superseded_finding_is_409(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, runtime: ReviewRuntime,
) -> None:  # fmt: skip
    homoglyph_project(client, project_id, session_factory, storage)
    rc = review_client(runtime, session_factory)
    s = rc.post(f"/api/v1/projects/{project_id}/reviews").json()
    sid, pend = s["session_id"], s["pending"]
    fid = pend["finding"]["id"]
    xid = pend["finding"]["field_ids"][0]
    with session_factory() as db:
        service.run_validation(db, uuid.UUID(project_id))  # newer run supersedes the finding
    r = resume(
        rc, sid, fid, "correct", corrected_value="15/СМР-2025",
        expected_field_seq=pend["finding"]["field_seqs"][xid],
    )  # fmt: skip
    assert r.status_code == 409, r.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(FieldReview)) == 0


def test_correction_blocked_by_inflight_validation_is_409(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, runtime: ReviewRuntime, engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    homoglyph_project(client, project_id, session_factory, storage)
    rc = review_client(runtime, session_factory)
    s = rc.post(f"/api/v1/projects/{project_id}/reviews").json()
    sid, pend = s["session_id"], s["pending"]
    fid = pend["finding"]["id"]
    xid = pend["finding"]["field_ids"][0]
    seq = pend["finding"]["field_seqs"][xid]

    pause = _Pause()
    orig = service._persist

    def paused(*a: Any, **k: Any) -> Any:
        out = orig(*a, **k)
        pause.hit()
        return out

    monkeypatch.setattr(service, "_persist", paused)

    def validate() -> None:
        with session_factory() as db:
            service.run_validation(db, uuid.UUID(project_id))

    result: dict[str, Any] = {}

    def correct() -> None:
        result["r"] = resume(
            rc, sid, fid, "correct", corrected_value="15/СМР-2025", expected_field_seq=seq
        )

    ta = threading.Thread(target=validate)
    ta.start()
    assert pause.reached.wait(30)
    tb = threading.Thread(target=correct)
    tb.start()
    _wait(lambda: "r" in result or _blocked_on_lock(engine), "correction done or lock-blocked")
    pause.release.set()
    ta.join(30)
    tb.join(30)
    assert result["r"].status_code == 409, result["r"].text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(FieldReview)) == 0
