"""Review graph on the real stack: PostgresSaver checkpoints + the real validation service."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload
from test_boq_pipeline import process_boq
from test_findings_api import homoglyph_output, process_contract

from qurylys.agents.review_graph import ReviewRuntime, SqlReviewBackend, build_postgres_runtime
from qurylys.agents.review_graph.start import run_start
from qurylys.api.errors import install_error_handlers
from qurylys.api.v1 import reviews
from qurylys.db.models import (
    ExtractedField,
    ExtractionRun,
    FieldReview,
    FindingEvent,
    ValidationFinding,
)
from qurylys.db.session import get_db
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


class SlowBackend(SqlReviewBackend):
    """Widens the race window of a concurrent resume."""

    def apply_decision(
        self, project_id: str, finding: dict[str, Any], decision: dict[str, Any]
    ) -> dict[str, Any]:
        time.sleep(0.6)
        return super().apply_decision(project_id, finding, decision)


@pytest.fixture
def conninfo(engine: Engine) -> str:
    return engine.url.set(drivername="postgresql").render_as_string(hide_password=False)


def new_runtime(
    conninfo: str, sf: sessionmaker[Session], backend_cls: type[SqlReviewBackend] = SqlReviewBackend
) -> ReviewRuntime:
    """A fresh graph + pool + checkpointer object, like a restarted process."""
    return build_postgres_runtime(conninfo, backend_cls(sf), sf)


def review_client(rt: ReviewRuntime, sf: sessionmaker[Session]) -> TestClient:
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(reviews.router, prefix="/api/v1")
    app.dependency_overrides[reviews.get_review_runtime] = lambda: rt
    # run the background start inline: these tests exercise the graph, not the queue
    app.dependency_overrides[reviews.get_start_dispatcher] = lambda: (
        lambda sid: run_start(rt, str(sid)) and None
    )

    def _db() -> Iterator[Session]:
        with sf() as s:
            yield s

    app.dependency_overrides[get_db] = _db
    return TestClient(app)


@pytest.fixture
def runtime(conninfo: str, session_factory: sessionmaker[Session]) -> Iterator[ReviewRuntime]:
    rt = new_runtime(conninfo, session_factory)
    yield rt
    rt.close()


def homoglyph_project(
    client: TestClient, project_id: str, sf: sessionmaker[Session], storage: LocalStorage
) -> str:
    from conftest import make_pdf

    r = upload(client, project_id, make_pdf("c"), "c.pdf", form={"doc_type": "contract"})
    run_job(uuid.UUID(r.json()["job_id"]), session_factory=sf, storage=storage,
            runner=StubRunner(homoglyph_output()))  # fmt: skip
    return str(r.json()["document_id"])


def resume(rc: TestClient, sid: str, fid: str, decision: str = "confirm", **kw: Any) -> Any:
    body = {"decision": decision, "finding_id": fid, "expected_version": 1, "reviewer": "ann", **kw}
    return rc.post(f"/api/v1/reviews/{sid}/resume", json=body)


def test_end_to_end_confirm_and_dismiss_with_real_service(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, runtime: ReviewRuntime,
) -> None:  # fmt: skip
    process_contract(client, project_id, session_factory, storage, "contract_ru")
    process_boq(client, project_id, session_factory, storage, "boq_ru_arith_error")
    rc = review_client(runtime, session_factory)

    s = rc.post(f"/api/v1/projects/{project_id}/reviews").json()
    sid = s["session_id"]
    first = s["pending"]
    assert (
        first["finding"]["rule_id"] == "boq.line_arithmetic.v1"
        and first["finding"]["severity"] == "error"
    )
    assert first["evidence"] and len(first["evidence"][0]["bbox"]) == 4
    assert first["model_suggestion"] is None  # no chat model configured

    r = resume(rc, sid, first["finding"]["id"], "dismiss", comment="округление")
    assert r.status_code == 200, r.text
    second = r.json()["pending"]
    assert second["finding"]["category"] == "requires_review"
    # Status-only decisions keep this validation snapshot and its finding identities.
    with session_factory() as db:
        first_row = db.get(ValidationFinding, uuid.UUID(first["finding"]["id"]))
        second_row = db.get(ValidationFinding, uuid.UUID(second["finding"]["id"]))
        assert first_row is not None and second_row is not None
        assert first_row.validation_run_id == second_row.validation_run_id

    done = resume(rc, sid, second["finding"]["id"], "confirm")
    assert done.status_code == 200 and done.json()["status"] == "completed"
    rep = done.json()["report"]
    assert (
        rep["counts"]["by_status"]["dismissed"] == 1
        and rep["counts"]["by_status"]["confirmed"] == 1
    )
    assert [d["actor"] for d in rep["decisions"]] == ["ann", "ann"] and rep["remaining_open"] == []

    with session_factory() as db:  # the audit trail is the existing finding_event log
        ev = db.scalars(select(FindingEvent).where(FindingEvent.actor == "ann")).all()
        assert {(e.to_status, e.comment) for e in ev} >= {
            ("dismissed", "округление"),
            ("confirmed", None),
        }


def test_correction_resolves_finding_through_review_service(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, runtime: ReviewRuntime,
) -> None:  # fmt: skip
    homoglyph_project(client, project_id, session_factory, storage)
    rc = review_client(runtime, session_factory)
    s = rc.post(f"/api/v1/projects/{project_id}/reviews").json()
    sid, pend = s["session_id"], s["pending"]
    assert pend["finding"]["rule_id"] == "contract.number_homoglyph.v1"
    fid = pend["finding"]["id"]

    assert resume(rc, sid, fid, "correct").status_code == 422  # no corrected_value
    seq = pend["finding"]["field_seqs"][pend["finding"]["field_ids"][0]]
    done = resume(
        rc, sid, fid, "correct", corrected_value="15/СМР-2025", comment="латиница",
        expected_field_seq=seq,
    )  # fmt: skip
    assert done.status_code == 200, done.text
    rep = done.json()["report"]
    assert (
        rep["counts"]["by_status"] == {"resolved_by_correction": 1} or rep["remaining_open"] == []
    )
    with session_factory() as db:
        old = db.get(ValidationFinding, uuid.UUID(fid))
        assert old is not None and old.status == "resolved_by_correction"


def test_durability_new_graph_instance_resumes_where_it_stopped(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, conninfo: str,
) -> None:  # fmt: skip
    process_contract(client, project_id, session_factory, storage, "contract_ru")
    process_boq(client, project_id, session_factory, storage, "boq_ru_arith_error")
    rt1 = new_runtime(conninfo, session_factory)
    s = review_client(rt1, session_factory).post(f"/api/v1/projects/{project_id}/reviews").json()
    sid, first = s["session_id"], s["pending"]
    rt1.close()  # "kill" the process-level graph, pool and checkpointer
    del rt1

    rt2 = new_runtime(conninfo, session_factory)  # same thread_id, brand-new objects
    try:
        rc = review_client(rt2, session_factory)
        again = rc.get(f"/api/v1/reviews/{sid}").json()
        assert again["status"] == "pending_decision" and again["pending"] == first
        r = resume(rc, sid, first["finding"]["id"], "dismiss")
        assert (
            r.status_code == 200 and r.json()["pending"]["finding"]["category"] == "requires_review"
        )
        assert r.json()["progress"]["decisions_applied"] == 1
    finally:
        rt2.close()
    rt3 = new_runtime(conninfo, session_factory)  # and once more after the second restart
    try:
        got = review_client(rt3, session_factory).get(f"/api/v1/reviews/{sid}").json()
        assert got["history"][0]["decision"] == "dismiss" and got["status"] == "pending_decision"
    finally:
        rt3.close()


def test_concurrent_resume_one_wins_other_gets_409(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session],
    storage: LocalStorage, conninfo: str,
) -> None:  # fmt: skip
    process_contract(client, project_id, session_factory, storage, "contract_ru")
    process_boq(client, project_id, session_factory, storage, "boq_ru_arith_error")
    rt_a = new_runtime(conninfo, session_factory, SlowBackend)
    rt_b = new_runtime(conninfo, session_factory, SlowBackend)  # a second "process"
    try:
        s = (
            review_client(rt_a, session_factory)
            .post(f"/api/v1/projects/{project_id}/reviews")
            .json()
        )
        sid, fid = s["session_id"], s["pending"]["finding"]["id"]
        results: list[Any] = []
        barrier = threading.Barrier(2)

        def go(rt: ReviewRuntime, who: str) -> None:
            rc = review_client(rt, session_factory)
            barrier.wait()
            results.append(resume(rc, sid, fid, "dismiss", reviewer=who))

        ts = [
            threading.Thread(target=go, args=(rt_a, "a")),
            threading.Thread(target=go, args=(rt_b, "b")),
        ]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
        loser = next(r for r in results if r.status_code == 409)
        assert loser.headers["content-type"].startswith("application/problem+json")
        rc = review_client(rt_a, session_factory)
        hist = rc.get(f"/api/v1/reviews/{sid}").json()["history"]
        assert len(hist) == 1 and hist[0]["outcome"] == "applied"  # exactly one decision applied
    finally:
        rt_a.close()
        rt_b.close()


def test_checkpoint_tables_live_in_their_own_schema(runtime: ReviewRuntime, engine: Engine) -> None:
    from sqlalchemy import text

    with engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_name LIKE 'checkpoint%'"
            )
        ).all()
    assert {r[0] for r in rows} == {"langgraph_checkpoints"}
    assert {r[1] for r in rows} >= {
        "checkpoints",
        "checkpoint_blobs",
        "checkpoint_writes",
        "checkpoint_migrations",
    }


def test_field_sequences_use_one_query_and_survive_reprocessing(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    engine: Engine,
) -> None:
    did = process_contract(client, project_id, session_factory, storage, "contract_ru")
    backend = SqlReviewBackend(session_factory)
    with session_factory() as db:
        fields = list(
            db.scalars(
                select(ExtractedField)
                .join(ExtractionRun)
                .where(ExtractionRun.document_id == uuid.UUID(did))
            )
        )
        assert len(fields) > 1
        reviewed = fields[0]
        for seq in (1, 2):
            db.add(
                FieldReview(
                    document_id=uuid.UUID(did),
                    field_name=reviewed.field_name,
                    seq=seq,
                    extracted_field_id=reviewed.id,
                    action="approve",
                    resulting_value=reviewed.normalized_value,
                    reviewer="ann",
                )
            )
        db.commit()
        # A later extraction of the same document/name inherits earlier human decisions.
        next_run = ExtractionRun(
            document_id=uuid.UUID(did),
            pipeline_version="synthetic-query-test",
            methods=["rule"],
            status="completed",
        )
        db.add(next_run)
        db.flush()
        copy = ExtractedField(
            extraction_run_id=next_run.id,
            field_name=reviewed.field_name,
            value_type=reviewed.value_type,
            normalized_value=reviewed.normalized_value,
            method=reviewed.method,
        )
        db.add(copy)
        db.commit()
        ids = {str(f.id) for f in fields} | {str(copy.id)}
        statements: list[str] = []

        def count(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
            statements.append(statement)

        event.listen(engine, "before_cursor_execute", count)
        try:
            one = backend._field_seqs(db, {str(reviewed.id)})
            assert len(statements) == 1 and one == {str(reviewed.id): 2}
            statements.clear()
            many = backend._field_seqs(db, ids | {str(uuid.uuid4())})
            assert len(statements) == 1
            assert many[str(reviewed.id)] == 2 and many[str(copy.id)] == 2
            assert len(many) == len(ids)
            statements.clear()
            assert backend._field_seqs(db, set()) == {} and statements == []
        finally:
            event.remove(engine, "before_cursor_execute", count)
