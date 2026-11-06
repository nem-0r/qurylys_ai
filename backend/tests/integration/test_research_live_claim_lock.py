# ruff: noqa: F811
"""Real separate PG connections protect a live invocation beyond its timestamp lease."""

import threading
import uuid
from contextlib import ExitStack
from typing import Any

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker
from test_research_pipeline import (  # noqa: F401
    NO_SLEEP,
    PARAMS,
    StubLlm,
    load_dataset,
    make_config,
    make_run,
    ok_response,
    pilot_setup,
    sf,
)

from qurylys.db.research_models import ExperimentConfig, ExperimentRun, ModelCall
from qurylys.research.claim_lock import live_call_lock
from qurylys.research.experiments import DEFAULT_LEASE_S, recover_orphans, resume_run
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.runner import CallResult, _claim, execute_call, execute_run

pytestmark = pytest.mark.integration


def test_live_model_call_is_not_reclaimed_after_timestamp_lease_expiry(
    sf: sessionmaker[Session],
) -> None:
    _ds, cfg_id, run = pilot_setup(sf)
    with sf.begin() as s:
        cfg = s.get_one(ExperimentConfig, cfg_id)
        cid = s.scalar(select(ModelCall.id).where(ModelCall.experiment_run_id == run).limit(1))
        s.execute(update(ExperimentRun).where(ExperimentRun.id == run).values(status="in_progress"))
        s.expunge(cfg)
    entered, release = threading.Event(), threading.Event()
    results: list[CallResult] = []
    errors: list[BaseException] = []

    def script(_number: int, request: Any) -> Any:
        entered.set()
        assert release.wait(10), "test did not release synthetic provider"
        return ok_response(req=request)

    llm = StubLlm(script)

    def work() -> None:
        try:
            results.append(
                execute_call(
                    sf, cid, cfg, provider_factory=llm, ledger=DbLedgerWriter(sf), settings=NO_SLEEP
                )
            )
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=work)
    worker.start()
    try:
        assert entered.wait(5)
        with sf.begin() as s:
            s.execute(
                update(ModelCall)
                .where(ModelCall.id == cid)
                .values(started_at=text("now() - interval '2 hours'"))
            )
        with sf.begin() as s:
            assert recover_orphans(s, run, older_than_s=DEFAULT_LEASE_S) == 0
            assert s.get_one(ModelCall, cid).status == "started"
        competitor = StubLlm(lambda *_: pytest.fail("duplicate model request"))
        assert (
            execute_call(
                sf,
                cid,
                cfg,
                provider_factory=competitor,
                ledger=DbLedgerWriter(sf),
                settings=NO_SLEEP,
            )
            == CallResult.SKIPPED
        )
        assert competitor.n_calls == 0
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive() and not errors
    assert results == [CallResult.EXECUTED] and llm.n_calls == 1


def test_lock_release_allows_recovery_after_worker_failure(sf: sessionmaker[Session]) -> None:
    _ds, cfg_id, run = pilot_setup(sf)
    with sf() as s:
        cfg = s.get_one(ExperimentConfig, cfg_id)
        cid = s.scalar(select(ModelCall.id).where(ModelCall.experiment_run_id == run).limit(1))
    token = uuid.uuid4()
    with (
        pytest.raises(RuntimeError, match="synthetic worker died"),
        live_call_lock(sf, token) as acquired,
    ):
        assert acquired and _claim(sf, cid, cfg, claim_token=token) is not None
        with sf.begin() as s:
            s.execute(
                update(ModelCall)
                .where(ModelCall.id == cid)
                .values(started_at=text("now() - interval '2 hours'"))
            )
        with sf.begin() as s:
            assert recover_orphans(s, run, older_than_s=DEFAULT_LEASE_S) == 0
        raise RuntimeError("synthetic worker died")
    with sf.begin() as s:
        assert recover_orphans(s, run, older_than_s=DEFAULT_LEASE_S) == 1
        assert s.get_one(ModelCall, cid).status == "pending"


def test_force_resume_explicitly_bypasses_a_live_lock(sf: sessionmaker[Session]) -> None:
    _ds, cfg_id, run = pilot_setup(sf)
    with sf() as s:
        cfg = s.get_one(ExperimentConfig, cfg_id)
        cid = s.scalar(select(ModelCall.id).where(ModelCall.experiment_run_id == run).limit(1))
    token = uuid.uuid4()
    with live_call_lock(sf, token) as acquired:
        assert acquired and _claim(sf, cid, cfg, claim_token=token) is not None
        with sf.begin() as s:
            s.execute(
                update(ExperimentRun).where(ExperimentRun.id == run).values(status="in_progress")
            )
            resume_run(s, run, force=True)
            assert s.get_one(ModelCall, cid).status == "pending"


def test_replacement_claim_stays_protected_after_old_worker_unlocks(
    sf: sessionmaker[Session],
) -> None:
    _ds, cfg_id, run = pilot_setup(sf)
    with sf.begin() as s:
        cfg = s.get_one(ExperimentConfig, cfg_id)
        cid = s.scalar(select(ModelCall.id).where(ModelCall.experiment_run_id == run).limit(1))
        s.execute(update(ExperimentRun).where(ExperimentRun.id == run).values(status="in_progress"))
    old_token, replacement_token = uuid.uuid4(), uuid.uuid4()
    with ExitStack() as old_worker:
        assert old_worker.enter_context(live_call_lock(sf, old_token))
        assert _claim(sf, cid, cfg, claim_token=old_token) is not None
        with sf.begin() as s:
            resume_run(s, run, force=True)
        with live_call_lock(sf, replacement_token) as acquired:
            assert acquired
            assert _claim(sf, cid, cfg, claim_token=replacement_token) is not None
            old_worker.close()
            with sf.begin() as s:
                s.execute(
                    update(ModelCall)
                    .where(ModelCall.id == cid)
                    .values(started_at=text("now() - interval '2 hours'"))
                )
            with sf.begin() as s:
                assert recover_orphans(s, run, older_than_s=DEFAULT_LEASE_S) == 0
                assert s.get_one(ModelCall, cid).claim_token == replacement_token
    with sf.begin() as s:
        assert recover_orphans(s, run, older_than_s=DEFAULT_LEASE_S) == 1


def test_old_unbounded_config_fails_before_building_or_calling_provider(
    sf: sessionmaker[Session],
) -> None:
    ds = load_dataset(sf)
    original = {**PARAMS, "timeout_s": 1000.0}
    cfg_id = make_config(sf, params=original)
    run = make_run(sf, cfg_id, ds)
    summary = execute_run(
        sf,
        run,
        provider_factory=lambda *_: pytest.fail("provider built"),
        ledger=DbLedgerWriter(sf),
        settings=NO_SLEEP,
    )
    assert summary.status == "failed"
    with sf() as s:
        assert s.get_one(ExperimentConfig, cfg_id).params == original
        assert "lease" in s.get_one(ExperimentRun, run).failure_reason
        assert {
            status
            for status in s.scalars(
                select(ModelCall.status).where(ModelCall.experiment_run_id == run)
            )
        } == {"pending"}
