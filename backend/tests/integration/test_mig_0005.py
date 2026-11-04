"""Migration 0005: research immutability hardening, budget reservations, claim token, cleanup."""

import multiprocessing
import uuid
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from qurylys.core.config import ModelPrice
from qurylys.db.models import Document, IdempotencyRecord, Project
from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    GoldLabel,
    GoldLine,
    LlmBudgetReservation,
    ModelCall,
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.inference.base import (
    BudgetExceededError,
    CallPurpose,
    LedgerEntry,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.research.experiments import recover_orphans
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.runner import _bump_attempt, _claim

pytestmark = pytest.mark.integration

RESET = (
    "model_call, experiment_run, experiment_config, gold_label, gold_line, sample_variant, "
    "research_sample, research_dataset, llm_call_ledger, llm_budget_reservation, "
    "idempotency_record, project CASCADE"
)


@pytest.fixture
def sf(engine: Engine) -> Iterator[sessionmaker[Session]]:
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role = replica"))  # skip TRUNCATE guards
        conn.execute(text(f"TRUNCATE {RESET}"))
    yield sessionmaker(bind=engine, expire_on_commit=False)


def _dataset(s: Session, kind: str = "pilot") -> ResearchDataset:
    d = ResearchDataset(name=f"ds-{uuid.uuid4().hex[:8]}", version=1, kind=kind)
    s.add(d)
    s.flush()
    return d


def _sample(s: Session, ds: ResearchDataset) -> ResearchSample:
    r = ResearchSample(
        dataset_id=ds.id,
        doc_type="boq",
        origin="synthetic",
        source_doc_ref=f"ref-{uuid.uuid4().hex[:6]}",
        source_doc_group="g",
        license_note="n",
    )
    s.add(r)
    s.flush()
    return r


def _variant(s: Session, smp: ResearchSample, condition: str = "RU_STANDARD") -> SampleVariant:
    v = SampleVariant(
        sample_id=smp.id,
        condition=condition,
        language="ru",
        terminology="standard",
        text="t",
        text_sha256="0" * 64,
        construction_method="original",
    )
    s.add(v)
    s.flush()
    return v


def _config(s: Session) -> ExperimentConfig:
    c = ExperimentConfig(
        name=f"cfg-{uuid.uuid4().hex[:8]}",
        provider="mock",
        model_id="m",
        prompt_version="v1",
        prompt_template_text={"system": "s", "user": "u"},
        call_order_seed=1,
        model_seed=1,
        bootstrap_seed=1,
    )
    s.add(c)
    s.flush()
    return c


def _freeze_a(sf: sessionmaker[Session]) -> tuple[Any, Any, Any, Any, Any]:
    """Frozen dataset A (sample+variant+line) and draft dataset B (one sample)."""
    with sf.begin() as s:
        a, b = _dataset(s), _dataset(s)
        sa = _sample(s, a)
        sb = _sample(s, b)
        va = _variant(s, sa)
        s.add(GoldLine(sample_id=sa.id, line_key="1", row_order=1, item_code_canonical="x"))
        ids = (a.id, b.id, sa.id, sb.id, va.id)
    with sf.begin() as s:
        s.execute(
            update(ResearchDataset).where(ResearchDataset.id == ids[0]).values(frozen_at=func.now())
        )
    return ids


# --------------------------------------------------------- #18 re-parenting / #19 truncate


def test_reparenting_out_of_frozen_dataset_is_blocked(sf: sessionmaker[Session]) -> None:
    a, b, sample_a, sample_b, variant_a = _freeze_a(sf)
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
        s.execute(
            update(SampleVariant).where(SampleVariant.id == variant_a).values(sample_id=sample_b)
        )
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
        s.execute(update(GoldLine).where(GoldLine.sample_id == sample_a).values(sample_id=sample_b))
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
        s.execute(update(ResearchSample).where(ResearchSample.id == sample_a).values(dataset_id=b))
    # and INTO a frozen dataset from a draft one
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
        s.execute(update(ResearchSample).where(ResearchSample.id == sample_b).values(dataset_id=a))


def test_moving_between_draft_datasets_still_works(sf: sessionmaker[Session]) -> None:
    with sf.begin() as s:
        d1, d2 = _dataset(s), _dataset(s)
        smp = _sample(s, d1)
        smp_id, d2_id = smp.id, d2.id
    with sf.begin() as s:
        s.execute(
            update(ResearchSample).where(ResearchSample.id == smp_id).values(dataset_id=d2_id)
        )


def test_gold_label_variant_must_belong_to_sample(sf: sessionmaker[Session]) -> None:
    with sf.begin() as s:
        d = _dataset(s)
        s1, s2 = _sample(s, d), _sample(s, d)
        v2 = _variant(s, s2)
        s1_id, v2_id = s1.id, v2.id
    with pytest.raises(IntegrityError, match="not a variant"), sf.begin() as s:
        s.add(
            GoldLabel(
                sample_id=s1_id, sample_variant_id=v2_id, field_name="f", annotator="a", role="A"
            )
        )


@pytest.mark.parametrize(
    "table",
    [
        "llm_call_ledger",
        "gold_label",
        "model_call",
        "experiment_run",
        "experiment_config",
        "research_dataset",
        "research_sample",
        "sample_variant",
        "gold_line",
        "analysis_run",
    ],
)
def test_truncate_is_blocked(sf: sessionmaker[Session], engine: Engine, table: str) -> None:
    with pytest.raises(DBAPIError, match="must not be truncated"), engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {table} CASCADE"))


def test_truncate_cascade_from_project_cannot_zero_ledger(
    sf: sessionmaker[Session], engine: Engine
) -> None:
    cfg = ModelConfig(provider="openai_compatible", model_id="m")
    DbLedgerWriter(sf).record(
        LedgerEntry(
            purpose=CallPurpose.CHAT,
            config=cfg,
            is_hosted=True,
            outcome="ok",
            cost_usd=Decimal("1.5"),
        )
    )
    with pytest.raises(DBAPIError), engine.begin() as conn:
        conn.execute(text("TRUNCATE project CASCADE"))
    assert DbLedgerWriter(sf).hosted_spend_usd() == Decimal("1.5")


# ------------------------------------------------------------------ #20 config immutability


def _pilot_run(s: Session, cfg: ExperimentConfig) -> ExperimentRun:
    ds = _dataset(s)
    run = ExperimentRun(config_id=cfg.id, dataset_id=ds.id, kind="pilot")
    s.add(run)
    s.flush()
    return run


def test_config_immutable_once_referenced_by_pilot_run(sf: sessionmaker[Session]) -> None:
    with sf.begin() as s:
        cfg = _config(s)
        _pilot_run(s, cfg)
        cid = cfg.id
    for values in ({"params": {"x": 1}}, {"model_id": "other"}, {"prompt_template_text": {"a": 1}}):
        with pytest.raises(IntegrityError, match="referenced by a run"), sf.begin() as s:
            s.execute(update(ExperimentConfig).where(ExperimentConfig.id == cid).values(**values))
    # bookkeeping (what freeze writes) and status transitions remain possible
    with sf.begin() as s:
        s.execute(
            update(ExperimentConfig)
            .where(ExperimentConfig.id == cid)
            .values(prompt_sha256="a" * 64, frozen_at=func.now(), status="frozen")
        )
    with sf.begin() as s:
        s.execute(
            update(ExperimentConfig).where(ExperimentConfig.id == cid).values(status="superseded")
        )
    with pytest.raises(IntegrityError), sf.begin() as s:
        s.execute(text("DELETE FROM experiment_config WHERE id = :i"), {"i": cid})


def test_unreferenced_config_stays_editable_and_deletable(sf: sessionmaker[Session]) -> None:
    with sf.begin() as s:
        cid = _config(s).id
    with sf.begin() as s:
        s.execute(update(ExperimentConfig).where(ExperimentConfig.id == cid).values(model_id="z"))
    with sf.begin() as s:
        s.execute(text("DELETE FROM experiment_config WHERE id = :i"), {"i": cid})


# ------------------------------------------------------------------ claim token fencing


def test_claim_token_fences_stale_worker(sf: sessionmaker[Session]) -> None:
    with sf.begin() as s:
        cfg = _config(s)
        run = _pilot_run(s, cfg)
        smp = _sample(s, _dataset(s))
        var = _variant(s, smp)
        call = ModelCall(
            experiment_run_id=run.id,
            sample_variant_id=var.id,
            repetition_index=0,
            order_position=0,
            rendered_prompt_text='{"system": "s", "user": "u"}',
            rendered_prompt_sha256="0" * 64,
        )
        s.add(call)
        s.flush()
        call_id, run_id = call.id, run.id
    first = _claim(sf, call_id, cfg)
    assert first is not None and isinstance(first.token, uuid.UUID)
    assert _claim(sf, call_id, cfg) is None  # already started
    with sf.begin() as s:
        assert recover_orphans(s, run_id) == 1
    second = _claim(sf, call_id, cfg)
    assert second is not None and second.token != first.token
    assert _bump_attempt(sf, first) is None  # stale worker fenced out
    assert _bump_attempt(sf, second) is not None
    with sf() as s:
        assert (
            s.scalar(select(ModelCall.claim_token).where(ModelCall.id == call_id)) == second.token
        )


# ------------------------------------------------------------------ budget reservations


def test_reserve_release_and_expiry(sf: sessionmaker[Session]) -> None:
    led = DbLedgerWriter(sf)
    cap = Decimal("1.00")
    r1 = led.reserve("chat", Decimal("0.60"), cap)
    with pytest.raises(BudgetExceededError):
        led.reserve("chat", Decimal("0.60"), cap)
    led.release(r1)
    led.release(r1)  # idempotent
    r2 = led.reserve("chat", Decimal("0.60"), cap, ttl_s=0.0)  # expires immediately
    assert r2 is not None
    # r2.0 expired unreleased: NOT forgotten (r2 round-2 #5) -- charged to the ledger
    with pytest.raises(BudgetExceededError):
        led.reserve("chat", Decimal("0.50"), cap)
    led.reserve("chat", Decimal("0.30"), cap)
    assert led.hosted_spend_usd() == Decimal("0.90")
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(LlmBudgetReservation)) == 3


class _Provider:
    is_hosted = True
    config = ModelConfig(provider="openai_compatible", model_id="m", max_output_tokens=1000)

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        return LlmResponse(
            raw_text="{}", input_tokens=1, output_tokens=1, latency_ms=1, cost_usd=Decimal("0.4")
        )


def test_guard_uses_db_reservations_and_records_spend(sf: sessionmaker[Session]) -> None:
    led = DbLedgerWriter(sf)
    prices = {"m": ModelPrice(input_per_1m=Decimal(0), output_per_1m=Decimal(100))}  # est 0.1
    g = BudgetGuard(
        _Provider(),
        led,
        hosted_enabled=True,
        budget_usd=Decimal("0.45"),
        prices=prices,
        purpose=CallPurpose.CHAT,
    )
    req = StructuredRequest(system="s", user="u", json_schema={}, schema_name="x")
    g.complete_structured(req)  # spends 0.4
    with pytest.raises(BudgetExceededError):
        g.complete_structured(req)  # 0.4 + 0.1 > 0.45
    with sf() as s:
        open_rows = s.scalar(
            select(func.count())
            .select_from(LlmBudgetReservation)
            .where(LlmBudgetReservation.released_at.is_(None))
        )
    assert open_rows == 0


def _race_worker(url: str, estimate: str, cap: str, attempts: int, out: Any) -> None:
    eng = create_engine(url)
    led = DbLedgerWriter(sessionmaker(bind=eng, expire_on_commit=False))
    won = 0
    for _ in range(attempts):
        try:
            led.reserve("research", Decimal(estimate), Decimal(cap))
            won += 1
        except BudgetExceededError:
            pass
    eng.dispose()
    out.put(won)


def test_two_process_budget_race_never_exceeds_cap(
    sf: sessionmaker[Session], engine: Engine
) -> None:
    url = engine.url.render_as_string(hide_password=False)
    ctx = multiprocessing.get_context("fork")
    out = ctx.Queue()
    procs = [
        ctx.Process(target=_race_worker, args=(url, "0.10", "2.00", 40, out)) for _ in range(3)
    ]
    for p in procs:
        p.start()
    won = sum(out.get(timeout=60) for _ in procs)
    for p in procs:
        p.join(60)
        assert p.exitcode == 0
    assert won == 20  # cap 2.00 / 0.10: exactly filled, never over
    with sf() as s:
        total = s.scalar(select(func.sum(LlmBudgetReservation.estimate_usd)))
    assert total == Decimal("2.00")


# ------------------------------------------------------------------ cleanup / indexes / columns


def test_purge_idempotency_records(sf: sessionmaker[Session], engine: Engine) -> None:
    def rec(key: str) -> IdempotencyRecord:
        return IdempotencyRecord(
            key=key, scope="x", request_hash="h", response_status=200, response_body={}
        )

    with sf.begin() as s:
        s.add_all([rec("old"), rec("new")])
        s.flush()
        s.execute(
            update(IdempotencyRecord)
            .where(IdempotencyRecord.key == "old")
            .values(created_at=func.now() - text("interval '5 days'"))
        )
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT purge_idempotency_records('72 hours')")) == 1
    with sf() as s:
        assert s.scalar(select(IdempotencyRecord.key)) == "new"


def test_indexes_and_processed_page_count(sf: sessionmaker[Session], engine: Engine) -> None:
    with engine.connect() as conn:
        names = {r[0] for r in conn.execute(text("SELECT indexname FROM pg_indexes"))}
    assert {
        "ix_idempotency_record_created_at",
        "ix_processing_job_active_status",
        "ix_model_call_claim_token",
        "ix_llm_budget_reservation_open",
    } <= names
    with sf.begin() as s:
        p = Project(name="p")
        s.add(p)
        s.flush()
        d = Document(
            project_id=p.id,
            filename_original="f.pdf",
            storage_key=uuid.uuid4().hex,
            sha256="1" * 64,
            size_bytes=1,
            page_count=500,
            processed_page_count=200,
        )
        s.add(d)
        s.flush()
        assert (d.page_count, d.processed_page_count) == (500, 200)
