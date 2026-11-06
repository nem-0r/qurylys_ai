# ruff: noqa: F811  (the `sf` fixture is re-exported from test_research_pipeline)
"""B3 #9/#10: research runs recover from PostgreSQL state alone; resume keeps live calls."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker
from test_research_api import api  # noqa: F401
from test_research_pipeline import counts, pilot_setup, sf  # noqa: F401

from qurylys.db.research_models import ExperimentRun, ModelCall
from qurylys.jobs.celery_app import celery_app
from qurylys.research import experiments as svc
from qurylys.research.reconciler import reconcile_runs

pytestmark = pytest.mark.integration


def _start_run(sf: sessionmaker[Session], run: Any) -> None:
    with sf.begin() as s:
        s.execute(
            update(ExperimentRun)
            .where(ExperimentRun.id == run)
            .values(
                status="in_progress",
                started_at=text("now() - interval '2 hours'"),
                created_at=text("now() - interval '3 hours'"),
            )
        )


def _claim_one(sf: sessionmaker[Session], run: Any, age_s: float) -> uuid.UUID:
    with sf.begin() as s:
        cid = s.scalars(
            select(ModelCall.id)
            .where(ModelCall.experiment_run_id == run)
            .order_by(ModelCall.order_position)
            .limit(1)
        ).one()
        s.execute(
            update(ModelCall)
            .where(ModelCall.id == cid)
            .values(
                status="started",
                attempts=1,
                claim_token=text("gen_random_uuid()"),
                started_at=text(f"now() - make_interval(secs => {age_s})"),
            )
        )
    return cid


def test_resume_leaves_live_claims_alone(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    _start_run(sf, run)
    live = _claim_one(sf, run, age_s=5)
    with sf.begin() as s:
        svc.resume_run(s, run)
    with sf() as s:
        assert s.get(ModelCall, live).status == "started"  # type: ignore[union-attr]


def test_resume_recovers_expired_claims_and_force_recovers_all(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    _start_run(sf, run)
    expired = _claim_one(sf, run, age_s=svc.DEFAULT_LEASE_S + 10)
    with sf.begin() as s:
        svc.resume_run(s, run)
    with sf() as s:
        assert s.get(ModelCall, expired).status == "pending"  # type: ignore[union-attr]
    fresh = _claim_one(sf, run, age_s=1)
    with sf.begin() as s:
        svc.resume_run(s, run, force=True)  # explicit operator override
    with sf() as s:
        assert s.get(ModelCall, fresh).status == "pending"  # type: ignore[union-attr]


def test_reconciler_republishes_lost_continuation(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    _start_run(sf, run)  # in_progress, 90 pending, nothing running, nothing enqueued
    published: list[uuid.UUID] = []
    assert reconcile_runs(sf, published.append, idle_s=600) == [run]
    assert published == [run]


def test_reconciler_skips_active_finished_and_live_runs(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    published: list[uuid.UUID] = []
    assert reconcile_runs(sf, published.append, idle_s=600) == []  # planned: operator starts it
    _start_run(sf, run)
    _claim_one(sf, run, age_s=5)  # a worker is actively calling the model
    assert reconcile_runs(sf, published.append, idle_s=600) == []
    with sf.begin() as s:
        s.execute(update(ExperimentRun).where(ExperimentRun.id == run).values(status="paused"))
    assert reconcile_runs(sf, published.append, idle_s=0) == []
    assert published == []


def test_reconciler_enqueue_failure_is_retried_next_pass(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    _start_run(sf, run)

    def broken(_r: uuid.UUID) -> None:
        raise ConnectionError("broker down")

    assert reconcile_runs(sf, broken, idle_s=600) == []
    ok: list[uuid.UUID] = []
    assert reconcile_runs(sf, ok.append, idle_s=600) == [run]
    assert counts(sf, run) == {"pending": 90}


def test_beat_schedule_contains_research_reconciler() -> None:
    celery_app.loader.import_default_modules()
    tasks = {e["task"] for e in celery_app.conf.beat_schedule.values()}
    assert "qurylys.research_reconcile" in tasks
    assert "qurylys.research_reconcile" in celery_app.tasks


def test_resume_api_survives_enqueue_failure(
    api: Any,
    sf: sessionmaker[Session],
) -> None:
    from fastapi.testclient import TestClient

    from qurylys.api.main import app
    from qurylys.api.v1.research import get_run_enqueuer

    client: TestClient = api[0]
    _ds, _cfg, run = pilot_setup(sf)
    with sf.begin() as s:
        s.execute(update(ExperimentRun).where(ExperimentRun.id == run).values(status="paused"))

    def broken(_r: uuid.UUID) -> None:
        raise ConnectionError("broker down")

    app.dependency_overrides[get_run_enqueuer] = lambda: broken
    r = client.post(f"/api/v1/research/runs/{run}/resume")
    # state is committed; the reconciler republishes, so the operator does not get a 500
    assert r.status_code == 202 and r.json()["status"] == "in_progress"


def test_terminal_only_run_is_reconciled_and_finalized_without_model_calls(
    sf: sessionmaker[Session],
) -> None:
    from test_research_pipeline import NO_SLEEP, StubLlm

    from qurylys.research.ledger import DbLedgerWriter
    from qurylys.research.runner import execute_run

    _ds, _cfg, run = pilot_setup(sf)
    _start_run(sf, run)
    with sf.begin() as s:
        s.execute(
            update(ModelCall)
            .where(ModelCall.experiment_run_id == run)
            .values(
                status="terminal",
                outcome="ok",
                failure_kind="none",
                finished_at=text("now() - interval '1 hour'"),
            )
        )
    llm = StubLlm(lambda *_args: pytest.fail("terminal call must never invoke the model"))
    published = reconcile_runs(
        sf,
        lambda rid: execute_run(
            sf,
            rid,
            provider_factory=llm,
            ledger=DbLedgerWriter(sf),
            settings=NO_SLEEP,
        ),
        idle_s=600,
    )
    assert published == [run]
    assert llm.n_calls == 0
    with sf() as s:
        completed = s.get_one(ExperimentRun, run)
        assert completed.status == "completed" and completed.terminal_calls == 90
    assert reconcile_runs(sf, lambda _rid: pytest.fail("completed run republished"), idle_s=0) == []
