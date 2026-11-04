"""Codex round-2 regressions #1-#5, #8, #9, #14 (research budget / freeze / identity), Postgres."""

import json
import shutil
import threading
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from test_mig_0005 import _dataset, _sample, _variant
from test_research_pipeline import (
    NO_SLEEP,
    PILOT_DIR,
    load_dataset,
    make_config,
    make_run,
)

from qurylys.core.config import ModelPrice, Settings
from qurylys.db.research_models import (
    ExperimentConfig,
    LlmBudgetReservation,
    LlmCallLedger,
    ModelCall,
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.inference.base import (
    BudgetExceededError,
    CallPurpose,
    LedgerEntry,
    LlmCallError,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.research import dataset as dataset_mod
from qurylys.research import ledger as ledger_mod
from qurylys.research import runner as runner_mod
from qurylys.research.dataset import freeze_dataset
from qurylys.research.ledger import DbLedgerWriter, lock_budget, release_in_session
from qurylys.research.providers import build_provider_factory
from qurylys.research.runner import InvocationMismatchError, execute_call

pytestmark = pytest.mark.integration

RESET = (
    "analysis_run, field_score, model_call, experiment_run, experiment_config, gold_label, "
    "gold_line, sample_variant, research_sample, research_dataset, glossary_term, glossary, "
    "llm_call_ledger, llm_budget_reservation CASCADE"
)


@pytest.fixture
def sf(engine: Engine) -> Iterator[sessionmaker[Session]]:
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(text(f"TRUNCATE {RESET}"))
    yield sessionmaker(bind=engine, expire_on_commit=False)


def _entry(cost: str, *, hosted: bool = True) -> LedgerEntry:
    return LedgerEntry(
        purpose=CallPurpose.RESEARCH,
        config=ModelConfig(provider="openai_compatible", model_id="m"),
        is_hosted=hosted,
        outcome="ok",
        cost_usd=Decimal(cost),
    )


def _open(sf: sessionmaker[Session]) -> int:
    with sf() as s:
        return (
            s.scalar(
                select(func.count())
                .select_from(LlmBudgetReservation)
                .where(LlmBudgetReservation.released_at.is_(None))
            )
            or 0
        )


def _ledger_rows(sf: sessionmaker[Session]) -> list[LlmCallLedger]:
    with sf() as s:
        return list(s.scalars(select(LlmCallLedger).order_by(LlmCallLedger.created_at)))


# ----------------------------------------------------------------------------- #1


def test_r2a_1_settlement_is_atomic_against_concurrent_reserve(sf: sessionmaker[Session]) -> None:
    """cap=$1, $1 reserved. B settles (pays $1 + releases) while A reserves $1: A must wait for
    the settlement and then see spend=1, reserved=0 -> refuse. (Old flow: A read spend before B's
    row and reserved after B's release -> both $1 allowed.)"""
    led = DbLedgerWriter(sf)
    cap = Decimal("1")
    rid = led.reserve("research", Decimal("1"), cap)
    outcome: list[Any] = []
    b = sf()
    b.begin()
    lock_budget(b)  # B's settlement transaction: lock, ledger row, release -- not yet committed
    b.add(ledger_mod.ledger_row(_entry("1")))
    b.flush()
    release_in_session(b, rid)

    def a() -> None:
        try:
            outcome.append(led.reserve("research", Decimal("1"), cap))
        except BudgetExceededError as e:
            outcome.append(e)

    t = threading.Thread(target=a)
    t.start()
    t.join(0.5)
    assert t.is_alive(), "reserve() must block on the settlement's budget lock"
    b.commit()
    b.close()
    t.join(5)
    assert len(outcome) == 1 and isinstance(outcome[0], BudgetExceededError)
    assert led.hosted_spend_usd() == Decimal("1")  # ledger + open reservations, no double count


def test_r2a_1_record_and_release_is_one_transaction(sf: sessionmaker[Session]) -> None:
    led = DbLedgerWriter(sf)
    rid = led.reserve("research", Decimal("0.5"), Decimal("1"))
    assert led.hosted_spend_usd() == Decimal("0.5")
    led.record_and_release(_entry("0.4"), rid)
    assert _open(sf) == 0 and led.hosted_spend_usd() == Decimal("0.4")


# ----------------------------------------------------------------------------- #4


class _Hosted:
    is_hosted = True
    config = ModelConfig(provider="openai_compatible", model_id="m", max_output_tokens=1000)

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        return LlmResponse(raw_text="{}", input_tokens=1, output_tokens=1, latency_ms=1,
                           cost_usd=Decimal("0.4"))  # fmt: skip


def test_r2a_4_failed_ledger_write_keeps_the_reservation(
    sf: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    led = DbLedgerWriter(sf)
    prices = {"m": ModelPrice(input_per_1m=Decimal(0), output_per_1m=Decimal(100))}
    g = BudgetGuard(_Hosted(), led, hosted_enabled=True, budget_usd=Decimal("1"), prices=prices)

    def boom(entry: LedgerEntry) -> Any:
        raise RuntimeError("db down")

    monkeypatch.setattr(ledger_mod, "ledger_row", boom)
    req = StructuredRequest(system="s", user="u", json_schema={}, schema_name="x")
    with pytest.raises(RuntimeError):
        g.complete_structured(req)
    monkeypatch.undo()
    assert _open(sf) == 1  # still held: spend is not forgotten
    assert led.hosted_spend_usd() == Decimal("0.1")  # the estimate keeps counting


# ----------------------------------------------------------------------------- #5


def test_r2a_5_expired_hold_becomes_a_ledger_charge(sf: sessionmaker[Session]) -> None:
    led = DbLedgerWriter(sf)
    cap = Decimal("1")
    led.reserve(
        "research", Decimal("0.6"), cap, provider="openai_compatible", model_id="m", ttl_s=0
    )
    with pytest.raises(BudgetExceededError):  # triggers the conversion; 0.6 + 0.6 > 1
        led.reserve("research", Decimal("0.6"), cap)
    rows = _ledger_rows(sf)
    assert len(rows) == 1 and rows[0].cost_usd == Decimal("0.6")
    assert rows[0].is_hosted and rows[0].model_id == "m" and "expired" in (rows[0].error or "")
    assert _open(sf) == 0
    assert led.hosted_spend_usd() == Decimal("0.6")  # forever, until reconciled
    assert led.hosted_spend_usd() == Decimal("0.6")  # idempotent: converted once


# ----------------------------------------------------------------------------- research runs


def _settings(**kw: Any) -> Settings:
    base: dict[str, Any] = {
        "hosted_llm_enabled": True,
        "hosted_llm_base_url": "https://api.example.com/v1",
        "hosted_llm_allowed_hosts": ["api.example.com"],
        "hosted_llm_api_key": SecretStr("k"),
        "hosted_llm_budget_usd": 5.0,
        "llm_prices": {
            "gpt-test-2026-01-01": ModelPrice(input_per_1m=Decimal(1), output_per_1m=Decimal(10))
        },
    }
    base.update(kw)
    return Settings(**base)


def _chat_ok(request: httpx.Request) -> httpx.Response:
    body = {
        "id": "r1",
        "choices": [{"message": {"content": '{"contract_number": "X"}'}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10},
    }
    return httpx.Response(200, json=body)


def _hosted_run(sf: sessionmaker[Session], tmp_path: Path) -> tuple[Any, Any, Any]:
    d = tmp_path / "hosted"
    shutil.copytree(PILOT_DIR, d)
    m = json.loads((d / "manifest.json").read_text())
    m["name"], m["hosted_use_permitted"] = "syn-hosted-r2a", True
    (d / "manifest.json").write_text(json.dumps(m))
    ds = load_dataset(sf, d)
    cfg = make_config(
        sf,
        "H-r2a",
        provider="openai_compatible",
        model_id="gpt-test-2026-01-01",
        is_hosted=True,
        hosted_opt_in=True,
        budget_cap_usd=Decimal("5"),
    )
    return ds, cfg, make_run(sf, cfg, ds)


def _first_call(sf: sessionmaker[Session], run: Any) -> Any:
    with sf() as s:
        return s.scalar(
            select(ModelCall.id)
            .where(ModelCall.experiment_run_id == run)
            .order_by(ModelCall.order_position)
        )


def _execute(
    sf: sessionmaker[Session], cfg_id: Any, run: Any, factory: Any, ledger: DbLedgerWriter
) -> Any:
    with sf() as s:
        config = s.get(ExperimentConfig, cfg_id)
        s.expunge_all()
    return execute_call(
        sf, _first_call(sf, run), config, provider_factory=factory, ledger=ledger, settings=NO_SLEEP
    )


def test_r2a_2_production_factory_uses_db_reservation_and_settles_atomically(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    _ds, cfg, run = _hosted_run(sf, tmp_path)
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["open"] = _open(sf)  # during the paid request the DB holds a reservation
        seen["spend_during"] = ledger.hosted_spend_usd()
        return _chat_ok(request)

    ledger = DbLedgerWriter(sf)
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        s.expunge_all()
    assert config is not None
    factory = build_provider_factory(
        config, "hosted", _settings(), ledger, confirmed_hosted=True,
        transport=httpx.MockTransport(handler),
    )  # fmt: skip
    _execute(sf, cfg, run, factory, ledger)
    assert seen["open"] == 1 and seen["spend_during"] > 0
    rows = _ledger_rows(sf)
    assert len(rows) == 1 and rows[0].outcome in ("ok", "model_failure")
    assert rows[0].cost_usd == Decimal("0.000200")  # 100 in * $1/M + 10 out * $10/M
    assert _open(sf) == 0
    assert ledger.hosted_spend_usd() == Decimal("0.0002")


def test_r2a_2_two_workers_cannot_spend_the_same_remaining_budget(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    """Cap fits ONE estimate. Worker A is inside its paid request when worker B starts: B must be
    refused by the DB reservation (old: process-local fallback let both through)."""
    _ds, cfg, run = _hosted_run(sf, tmp_path)
    ledger = DbLedgerWriter(sf)
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        s.expunge_all()
    assert config is not None
    # estimate for this request is ~ (chars/3+1)*1/M + 2048*10/M ~ 0.0205; cap fits one
    settings = _settings(hosted_llm_budget_usd=0.03)
    results: dict[str, Any] = {}
    inside = threading.Event()
    release = threading.Event()

    def slow(request: httpx.Request) -> httpx.Response:
        inside.set()
        release.wait(5)
        return _chat_ok(request)

    fa = build_provider_factory(config, "hosted", settings, ledger, confirmed_hosted=True,
                                transport=httpx.MockTransport(slow))  # fmt: skip
    fb = build_provider_factory(config, "hosted", settings, ledger, confirmed_hosted=True,
                                transport=httpx.MockTransport(_chat_ok))  # fmt: skip
    with sf() as s:
        ids = list(
            s.scalars(
                select(ModelCall.id)
                .where(ModelCall.experiment_run_id == run)
                .order_by(ModelCall.order_position)
                .limit(2)
            )
        )

    def worker(name: str, factory: Any, cid: Any) -> None:
        results[name] = execute_call(
            sf, cid, config, provider_factory=factory, ledger=ledger, settings=NO_SLEEP
        )

    ta = threading.Thread(target=worker, args=("a", fa, ids[0]))
    ta.start()
    assert inside.wait(5)
    worker("b", fb, ids[1])
    release.set()
    ta.join(10)
    assert results["b"] is runner_mod.CallResult.BUDGET_STOP
    assert results["a"] is runner_mod.CallResult.EXECUTED


def test_r2a_3_possibly_billed_failure_is_charged(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    _ds, cfg, run = _hosted_run(sf, tmp_path)
    ledger = DbLedgerWriter(sf)
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        s.expunge_all()
    assert config is not None

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)  # sent, maybe billed

    factory = build_provider_factory(config, "hosted", _settings(), ledger, confirmed_hosted=True,
                                     transport=httpx.MockTransport(timeout))  # fmt: skip
    _execute(sf, cfg, run, factory, ledger)
    rows = _ledger_rows(sf)
    assert rows and all(r.outcome == "infra_failure" for r in rows)
    assert all((r.cost_usd or 0) > 0 for r in rows), "paid-but-failed attempts must be charged"
    assert _open(sf) == 0
    assert ledger.hosted_spend_usd() == sum((r.cost_usd for r in rows), Decimal(0))


def test_r2a_4_runner_commit_failure_keeps_reservation(
    sf: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ds, cfg, run = _hosted_run(sf, tmp_path)
    ledger = DbLedgerWriter(sf)
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        s.expunge_all()
    assert config is not None
    factory = build_provider_factory(config, "hosted", _settings(), ledger, confirmed_hosted=True,
                                     transport=httpx.MockTransport(_chat_ok))  # fmt: skip

    def boom(entry: LedgerEntry) -> Any:
        raise RuntimeError("ledger write failed")

    monkeypatch.setattr(runner_mod, "ledger_row", boom)
    with pytest.raises(RuntimeError):
        _execute(sf, cfg, run, factory, ledger)
    monkeypatch.undo()
    assert _open(sf) == 1 and not _ledger_rows(sf)
    assert ledger.hosted_spend_usd() > 0


# ----------------------------------------------------------------------------- #8 / #9


def test_r2a_8_freeze_locks_dataset_before_validation(
    sf: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch, engine: Engine
) -> None:
    ds_id = load_dataset(sf, freeze=False)
    probe: dict[str, Any] = {}
    real = dataset_mod.validate_dataset

    def spying(session: Session, dataset_id: Any, **kw: Any) -> Any:
        # another transaction tries to change a variant while freeze is validating/hashing
        with engine.connect() as c:
            try:
                with c.begin():
                    c.execute(text("SET LOCAL lock_timeout = '300ms'"))
                    c.execute(update(SampleVariant).values(text="changed-mid-freeze"))
                probe["blocked"] = False
            except DBAPIError:
                probe["blocked"] = True
        return real(session, dataset_id, **kw)

    monkeypatch.setattr(dataset_mod, "validate_dataset", spying)
    with sf.begin() as s:
        freeze_dataset(s, ds_id)
    assert probe["blocked"] is True, "dataset must be locked FOR UPDATE before validation"
    with sf() as s:
        ds = s.get(ResearchDataset, ds_id)
        assert ds and ds.frozen_at is not None
        assert s.scalar(select(func.count()).where(SampleVariant.text == "changed-mid-freeze")) == 0


def test_r2a_9_reparenting_cannot_bypass_the_freeze_lock(
    sf: sessionmaker[Session], engine: Engine
) -> None:
    with sf.begin() as s:
        a, b = _dataset(s), _dataset(s)
        smp = _sample(s, a)
        v = _variant(s, smp)
        ids = (b.id, smp.id, v.id)
    t1 = sf()
    t1.begin()
    t1.execute(update(SampleVariant).where(SampleVariant.id == ids[2]).values(text="t1 edit"))
    # T2: move the variant's sample to draft B while T1 is mid-flight
    blocked: list[bool] = []

    def t2() -> None:
        with engine.connect() as c:
            try:
                with c.begin():
                    c.execute(text("SET LOCAL lock_timeout = '500ms'"))
                    c.execute(
                        update(ResearchSample)
                        .where(ResearchSample.id == ids[1])
                        .values(dataset_id=ids[0])
                    )
                blocked.append(False)
            except DBAPIError:
                blocked.append(True)

    th = threading.Thread(target=t2)
    th.start()
    th.join(5)
    t1.commit()
    t1.close()
    assert blocked == [True], "re-parenting must wait for the child writer's parent-sample lock"
    # and the reverse order: sample moved first -> variant edit sees the NEW dataset
    with sf.begin() as s:
        s.execute(
            update(ResearchSample).where(ResearchSample.id == ids[1]).values(dataset_id=ids[0])
        )
        s.execute(
            update(ResearchDataset).where(ResearchDataset.id == ids[0]).values(frozen_at=func.now())
        )
    with pytest.raises(DBAPIError, match="frozen"), sf.begin() as s:
        s.execute(update(SampleVariant).where(SampleVariant.id == ids[2]).values(text="late"))


# ----------------------------------------------------------------------------- #14


def _ollama_handler(digest: str, chat_calls: list[int]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen:8b", "digest": digest}]})
        chat_calls.append(1)
        return _chat_ok(request)

    return handler


def _ollama_cfg(sf: sessionmaker[Session], frozen: str) -> tuple[Any, Any, Any]:
    ds = load_dataset(sf)
    cfg = make_config(sf, "O-r2a", provider="ollama", model_id="qwen:8b", model_digest=frozen)
    return ds, cfg, make_run(sf, cfg, ds)


def test_r2a_14_digest_mismatch_is_refused_before_any_request(sf: sessionmaker[Session]) -> None:
    _ds, cfg, run = _ollama_cfg(sf, "a" * 64)
    chat: list[int] = []
    ledger = DbLedgerWriter(sf)
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        s.expunge_all()
    assert config is not None
    factory = build_provider_factory(
        config, "ollama", Settings(), ledger, confirmed_hosted=False,
        transport=httpx.MockTransport(_ollama_handler("b" * 64, chat)),
    )  # fmt: skip
    with pytest.raises(InvocationMismatchError, match="digest"):
        _execute(sf, cfg, run, factory, ledger)
    assert chat == []  # the retagged weights were never called
    with sf() as s:
        mc = s.get(ModelCall, _first_call(sf, run))
        assert mc and mc.status == "pending" and mc.attempts == 0


def test_r2a_14_matching_digest_runs(sf: sessionmaker[Session]) -> None:
    _ds, cfg, run = _ollama_cfg(sf, "a" * 64)
    chat: list[int] = []
    ledger = DbLedgerWriter(sf)
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        s.expunge_all()
    assert config is not None
    factory = build_provider_factory(
        config, "ollama", Settings(), ledger, confirmed_hosted=False,
        transport=httpx.MockTransport(_ollama_handler("sha256:" + "A" * 64, chat)),
    )  # fmt: skip
    _execute(sf, cfg, run, factory, ledger)
    assert chat == [1]


def test_r2a_14_unreachable_tags_endpoint_is_an_infra_failure_not_a_pass(
    sf: sessionmaker[Session],
) -> None:
    from qurylys.research.model_identity import ollama_digest_fetcher

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    fetch = ollama_digest_fetcher("http://localhost:11434", transport=httpx.MockTransport(down))
    with pytest.raises(LlmCallError):
        fetch("qwen:8b")


def _unused() -> None:  # keep create_engine import used for future multi-process variants
    _ = create_engine
