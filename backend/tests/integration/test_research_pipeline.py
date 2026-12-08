"""Research pipeline against real Postgres: import, freeze, resumable idempotent runs."""

import importlib.util
import json
import shutil
import threading
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    LlmCallLedger,
    ModelCall,
    ResearchDataset,
    SampleVariant,
)
from qurylys.evaluation.normalize import NORMALIZATION_VERSION
from qurylys.inference.base import (
    BudgetExceededError,
    CallPurpose,
    LedgerEntry,
    LlmCallError,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)
from qurylys.research import experiments as svc
from qurylys.research.dataset import (
    DatasetImportError,
    freeze_dataset,
    import_dataset,
    validate_dataset,
)
from qurylys.research.errors import (
    DatasetValidationError,
    FreezeError,
    FrozenConfigError,
    InvalidTransitionError,
    RunRefusedError,
)
from qurylys.research.freeze import FreezeInputs, freeze_config, verify_frozen
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.runner import RunnerSettings, execute_run

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "research"
PILOT_DIR = FIXTURES / "synthetic_pilot_v1"
_spec = importlib.util.spec_from_file_location("make_synthetic", FIXTURES / "make_synthetic.py")
assert _spec and _spec.loader
make_synthetic = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_synthetic)

RESEARCH_TABLES = (
    "analysis_run, field_score, llm_call_ledger, model_call, experiment_run, experiment_config,"
    " gold_label, gold_line, sample_variant, research_sample, research_dataset,"
    " glossary_term, glossary"
)
TEMPLATE = {
    "contract": {"system": "Extract contract fields.", "user": "JSON only.\n{document_text}"},
    "boq": {"system": "Extract BoQ lines.", "user": "JSON only.\n{document_text}"},
}
SCHEMA = {"contract": {"type": "object"}, "boq": {"type": "object"}}
# Normalisation/scoring hashes are computed from the installed code at freeze (review #3).
# A config bound to a final dataset must name its protocol profile explicitly.
FREEZE_IN: dict[str, Any] = {"protocol_profile": "product_default"}
PARAMS: dict[str, Any] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "max_output_tokens": 2048,
    "retry": {"max_attempts": 3, "backoff_base_s": 1.0},
}
NO_SLEEP = RunnerSettings(sleep=lambda _s: None)


class SimulatedCrash(BaseException):
    """Process death: deliberately not an Exception, so nothing in the runner can swallow it."""


class StubLlm:
    """Scripted provider FACTORY: `llm(cfg)` returns a provider configured with exactly `cfg`
    (as the production factories do), sharing counters. `script(call_no, request)` may raise
    or return a response. `model_id` / `override` simulate a provider that ignores the
    frozen invocation settings."""

    def __init__(
        self,
        script: Callable[[int, StructuredRequest], LlmResponse] | None = None,
        *,
        hosted: bool = False,
        model_id: str | None = None,
        override: dict[str, Any] | None = None,
    ) -> None:
        self._hosted = hosted
        self._override = {**({"model_id": model_id} if model_id else {}), **(override or {})}
        self.script = script
        self.lock = threading.Lock()
        self.n_calls = 0
        self.prompts: list[str] = []
        self.seeds: list[int | None] = []

    def __call__(self, cfg: ModelConfig) -> "_Bound":
        return _Bound(self, cfg.model_copy(update=self._override))

    def complete(self, cfg: ModelConfig, request: StructuredRequest) -> LlmResponse:
        with self.lock:
            self.n_calls += 1
            n = self.n_calls
            self.prompts.append(request.user)
            self.seeds.append(cfg.seed)
        if self.script is not None:
            return self.script(n, request)
        return ok_response(req=request)


class _Bound:
    def __init__(self, owner: StubLlm, cfg: ModelConfig) -> None:
        self._owner, self._cfg = owner, cfg

    @property
    def config(self) -> ModelConfig:
        return self._cfg

    @property
    def is_hosted(self) -> bool:
        return self._owner._hosted

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        return self._owner.complete(self._cfg, request)


def ok_response(cost: str | None = None, *, req: StructuredRequest | None = None) -> LlmResponse:
    if req is not None and req.schema_name == "boq":
        return LlmResponse(
            raw_text='{"lines": []}', parsed={"lines": []}, finish_reason="stop", latency_ms=1,
            cost_usd=Decimal(cost) if cost else None,
        )  # fmt: skip
    return LlmResponse(
        raw_text='{"contract_number": "X"}',
        parsed={"contract_number": "X"},
        finish_reason="stop",
        input_tokens=10,
        output_tokens=5,
        latency_ms=1,
        cost_usd=Decimal(cost) if cost else None,
    )


@pytest.fixture
def sf(engine: Engine) -> Iterator[sessionmaker[Session]]:
    with engine.begin() as conn:
        # throwaway DB: bypass the research TRUNCATE guards (superuser only)
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(text(f"TRUNCATE {RESEARCH_TABLES} CASCADE"))
    yield sessionmaker(bind=engine, expire_on_commit=False)


def load_dataset(
    sf: sessionmaker[Session], directory: Path = PILOT_DIR, *, freeze: bool = True
) -> Any:
    with sf.begin() as s:
        ds = import_dataset(s, directory)
        if freeze:
            freeze_dataset(s, ds.id)
        return ds.id


def make_config(sf: sessionmaker[Session], name: str = "E-test", **kw: Any) -> Any:
    args: dict[str, Any] = {
        "name": name,
        "prompt_version": "v1",
        "provider": "mock",
        "model_id": "mock-1",
        "prompt_template_text": TEMPLATE,
        "output_schema": SCHEMA,
        "params": PARAMS,
    }
    args.update(kw)
    with sf.begin() as s:
        return svc.create_config(s, **args).id


def make_run(
    sf: sessionmaker[Session], config_id: Any, dataset_id: Any, kind: str = "pilot"
) -> Any:
    with sf.begin() as s:
        return svc.create_run(s, config_id, dataset_id, kind).id


def counts(sf: sessionmaker[Session], run_id: Any) -> dict[str, int]:
    with sf() as s:
        rows = s.execute(
            select(ModelCall.status, func.count())
            .where(ModelCall.experiment_run_id == run_id)
            .group_by(ModelCall.status)
        ).all()
    return dict(rows)  # type: ignore[arg-type]


def test_text_only_runner_refuses_path_b_creation(sf: sessionmaker[Session]) -> None:
    dataset_id = load_dataset(sf, freeze=False)
    config_id = make_config(sf, path="B")
    with sf() as session:
        with pytest.raises(RunRefusedError, match="dedicated PDF/OCR/VLM protocol"):
            svc.create_run(session, config_id, dataset_id, "pilot")
        assert session.scalar(select(func.count()).select_from(ExperimentRun)) == 0
        assert session.scalar(select(func.count()).select_from(ModelCall)) == 0


def test_legacy_path_b_cannot_invoke_a_text_model(sf: sessionmaker[Session]) -> None:
    dataset_id = load_dataset(sf, freeze=False)
    config_id = make_config(sf, path="B")
    with sf.begin() as session:
        legacy = ExperimentRun(config_id=config_id, dataset_id=dataset_id, kind="pilot")
        session.add(legacy)
        session.flush()
        run_id = legacy.id

    def forbidden_provider(_config: ModelConfig) -> Any:
        pytest.fail("a Path B run must not construct a text-only provider")

    result = execute_run(
        sf, run_id=run_id, provider_factory=forbidden_provider, ledger=DbLedgerWriter(sf)
    )
    assert result.status == "failed"
    with sf() as session:
        saved = session.get(ExperimentRun, run_id)
        assert saved is not None and saved.status == "failed"
        assert "dedicated PDF/OCR/VLM protocol" in (saved.failure_reason or "")
        assert session.scalar(select(func.count()).select_from(LlmCallLedger)) == 0


def pilot_setup(sf: sessionmaker[Session]) -> tuple[Any, Any, Any]:
    ds = load_dataset(sf)
    cfg = make_config(sf)
    return ds, cfg, make_run(sf, cfg, ds)


# --- dataset import / validation ------------------------------------------------------------


def test_import_synthetic_pilot_fixture_and_agreement(sf: sessionmaker[Session]) -> None:
    ds_id = load_dataset(sf, freeze=False)
    with sf() as s:
        report = validate_dataset(s, ds_id)
        assert report.ok, report.issues
        assert report.counts == {"contract": 2, "boq": 3}
        n_variants = s.scalar(select(func.count()).select_from(SampleVariant))
        assert n_variants == 30
        # one of two contracts disagrees on contract_number (fixture built with --disagree)
        ag = report.agreement["contract_number"]
        assert (ag.n, ag.agreed, ag.percent) == (2, 1, 0.5)
        assert report.agreement["quantity"].percent == 1.0
        assert report.agreement["currency"].kappa is None

        seen: list[tuple[Any, Any]] = []
        report2 = validate_dataset(
            s, ds_id, kappa_fn=lambda a, b: seen.append((list(a), list(b))) or 0.5
        )
        assert report2.agreement["currency"].kappa == 0.5 and seen


def test_validation_reports_gaps_and_overlap(sf: sessionmaker[Session], tmp_path: Path) -> None:
    pilot_id = load_dataset(sf)
    # final dataset: reuses pilot source groups, lacks a condition and annotator B labels
    d = make_synthetic.write_dataset(tmp_path / "f", "syn-final", "final", 15, 15, "SYN-PILOT")
    m = json.loads((d / "manifest.json").read_text())
    del m["samples"][0]["variants"]["KZ_VARIANT"]
    m["samples"][1]["gold_labels"] = [x for x in m["samples"][1]["gold_labels"] if x["role"] == "A"]
    m["samples"][2]["gold_labels"] = []
    m["samples"][3]["variants"]["RU_STANDARD"]["verified_by"] = None
    (d / "manifest.json").write_text(json.dumps(m))
    final_id = load_dataset(sf, d, freeze=False)
    with sf() as s:
        report = validate_dataset(s, final_id)
        codes = {i.code for i in report.issues}
        assert {
            "missing_condition",
            "missing_annotator",
            "no_gold_labels",
            "text_not_verified",
            "pilot_final_overlap",
        } <= codes
        pilot_report = validate_dataset(s, pilot_id)
        assert "pilot_final_overlap" in {i.code for i in pilot_report.issues}
    with pytest.raises(DatasetValidationError), sf.begin() as s:
        freeze_dataset(s, final_id)


def test_wrong_counts_and_bad_manifest(sf: sessionmaker[Session], tmp_path: Path) -> None:
    d = make_synthetic.write_dataset(tmp_path / "f", "syn-small", "final", 14, 15, "SYN-F")
    ds = load_dataset(sf, d, freeze=False)
    with sf() as s:
        issues = validate_dataset(s, ds).issues
        assert [i.code for i in issues] == ["wrong_count"]
    with pytest.raises(DatasetImportError, match="already exists"), sf.begin() as s:
        import_dataset(s, d)
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "manifest.json").write_text('{"name": "x"}')
    with pytest.raises(DatasetImportError, match="invalid manifest"), sf.begin() as s:
        import_dataset(s, tmp_path / "bad")


def test_text_hash_mismatch_and_path_escape_rejected(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    d = tmp_path / "ds"
    shutil.copytree(PILOT_DIR, d)
    m = json.loads((d / "manifest.json").read_text())
    m["samples"][0]["variants"]["RU_STANDARD"]["sha256"] = "0" * 64
    (d / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(DatasetImportError, match="sha256 mismatch"), sf.begin() as s:
        import_dataset(s, d)
    m["samples"][0]["variants"]["RU_STANDARD"]["sha256"] = None
    m["samples"][0]["variants"]["RU_STANDARD"]["file"] = "../../outside.txt"
    (d / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(DatasetImportError, match="escapes"), sf.begin() as s:
        import_dataset(s, d)


def test_frozen_dataset_rejects_changes_and_labels_are_append_only(
    sf: sessionmaker[Session],
) -> None:
    ds_id = load_dataset(sf)
    with sf() as s:
        ds = s.get(ResearchDataset, ds_id)
        assert ds and ds.frozen_at is not None and len(ds.content_hash or "") == 64
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
        s.execute(update(SampleVariant).values(text="tampered"))
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
        s.execute(text("DELETE FROM gold_line"))
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
        s.execute(update(ResearchDataset).values(name="renamed"))
    with pytest.raises(IntegrityError, match="append-only"), sf.begin() as s:
        s.execute(text("UPDATE gold_label SET canonical_value = 'z'"))
    with pytest.raises(IntegrityError, match="append-only"), sf.begin() as s:
        s.execute(text("DELETE FROM gold_label"))


# --- runs -----------------------------------------------------------------------------------


def test_pilot_plan_is_pre_inserted_with_exact_prompts(sf: sessionmaker[Session]) -> None:
    _ds, cfg, run = pilot_setup(sf)
    assert counts(sf, run) == {"pending": 90}
    with sf() as s:
        calls = list(s.scalars(select(ModelCall).where(ModelCall.experiment_run_id == run)))
        assert sorted(c.order_position for c in calls) == list(range(90))
        assert {c.repetition_index for c in calls} == {0, 1, 2}
        config = s.get(ExperimentConfig, cfg)
        assert config
        assert {c.model_seed_used for c in calls} == {config.model_seed + r for r in range(3)}
        payload = json.loads(calls[0].rendered_prompt_text)
        assert payload["system"] and "[SYNTHETIC]" in payload["user"]
        r = s.get(ExperimentRun, run)
        assert r and r.planned_calls == 90 and r.status == "planned"


def test_run_to_completion_stores_raw_outputs_and_ledger(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)

    def script(call_no: int, req: StructuredRequest) -> LlmResponse:
        if call_no % 10 == 0:  # model failure: must be recorded, never retried
            return LlmResponse(raw_text="not json", parse_error="bad", latency_ms=1)
        return ok_response(req=req)

    llm = StubLlm(script)
    summary = execute_run(
        sf, run, provider_factory=llm, ledger=DbLedgerWriter(sf), settings=NO_SLEEP
    )
    assert summary.status == "completed" and summary.executed == 90 and llm.n_calls == 90
    assert counts(sf, run) == {"terminal": 90}
    with sf() as s:
        r = s.get(ExperimentRun, run)
        assert r and (r.terminal_calls, r.model_failed_calls, r.infra_failed_calls) == (90, 9, 0)
        bad = s.scalars(select(ModelCall).where(ModelCall.outcome == "invalid_json")).all()
        assert len(bad) == 9 and all(c.attempts == 1 and c.raw_text == "not json" for c in bad)
        assert s.scalar(select(func.count()).select_from(LlmCallLedger)) == 90


def test_terminal_calls_are_immutable_and_never_deleted(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    execute_run(sf, run, provider_factory=StubLlm(), ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    with pytest.raises(IntegrityError, match="immutable"), sf.begin() as s:
        s.execute(update(ModelCall).values(raw_text="rewritten"))
    with pytest.raises(IntegrityError, match="never deleted"), sf.begin() as s:
        s.execute(text("DELETE FROM model_call"))
    with pytest.raises(IntegrityError, match="append-only"), sf.begin() as s:
        s.execute(text("UPDATE llm_call_ledger SET cost_usd = 0"))


def test_kill_mid_run_and_resume_gives_exactly_90_terminal(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)

    def die_at_37(call_no: int, req: StructuredRequest) -> LlmResponse:
        if call_no == 37:
            raise SimulatedCrash
        return ok_response(req=req)

    first = StubLlm(die_at_37)
    with pytest.raises(SimulatedCrash):
        execute_run(sf, run, provider_factory=first, ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    assert counts(sf, run) == {"terminal": 36, "started": 1, "pending": 53}

    # operator resumes: the in-flight call is an orphan and is retried once (BP-09 A4)
    with sf.begin() as s:
        svc.resume_run(s, run, force=True)
    second = StubLlm()
    summary = execute_run(
        sf, run, provider_factory=second, ledger=DbLedgerWriter(sf), settings=NO_SLEEP
    )
    assert summary.status == "completed"
    assert second.n_calls == 54  # 53 pending + the orphan, no already-terminal call repeated
    assert counts(sf, run) == {"terminal": 90}
    with sf() as s:
        keys = s.execute(
            select(ModelCall.sample_variant_id, ModelCall.repetition_index).where(
                ModelCall.experiment_run_id == run
            )
        ).all()
        assert len(set(keys)) == 90
        orphan = s.scalars(select(ModelCall).where(ModelCall.attempts == 2)).all()
        assert len(orphan) == 1 and orphan[0].order_position == 36  # attempt count keeps the orphan
        assert s.scalar(select(func.count()).where(ModelCall.outcome.is_(None))) == 0
    # redelivery of a finished run is a no-op
    again = StubLlm()
    execute_run(sf, run, provider_factory=again, ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    assert again.n_calls == 0


def test_concurrent_workers_never_duplicate_a_call(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    llm = StubLlm()
    ledger = DbLedgerWriter(sf)
    errors: list[BaseException] = []

    def work() -> None:
        try:
            execute_run(sf, run, provider_factory=llm, ledger=ledger, settings=NO_SLEEP)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert llm.n_calls == 90
    assert counts(sf, run) == {"terminal": 90}
    with sf() as s:
        assert s.get(ExperimentRun, run).status == "completed"  # type: ignore[union-attr]
        assert s.scalar(select(func.count()).select_from(LlmCallLedger)) == 90


def test_infra_failures_retried_model_failures_never(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    sleeps: list[float] = []

    def script(call_no: int, req: StructuredRequest) -> LlmResponse:
        # key on call order: calls 1-2 fail then 3 succeeds (same stored call, 3 attempts);
        # calls 4-6 fail forever for that call; call 7 is a model failure
        if call_no in (1, 2):
            raise LlmCallError("timeout")
        if call_no in (4, 5, 6):
            raise LlmCallError("503")
        if call_no == 7:
            return LlmResponse(raw_text="oops", parse_error="x", latency_ms=1)
        return ok_response(req=req)

    llm = StubLlm(script)
    settings = RunnerSettings(sleep=sleeps.append)  # retry policy comes from config params
    execute_run(
        sf, run, provider_factory=llm, ledger=DbLedgerWriter(sf), settings=settings, max_calls=3
    )
    with sf() as s:
        first_three = s.scalars(
            select(ModelCall)
            .where(ModelCall.status == "terminal")
            .order_by(ModelCall.order_position)
        ).all()
        a, b, c = first_three
        assert (a.outcome, a.attempts, a.failure_kind) == ("ok", 3, "none")
        assert (b.outcome, b.attempts, b.failure_kind) == ("infra_failure", 3, "infra")
        assert b.raw_text is None and "503" in (b.error or "")
        assert (c.outcome, c.attempts, c.failure_kind) == ("invalid_json", 1, "model")
        ledger = s.scalars(
            select(LlmCallLedger.outcome).where(LlmCallLedger.model_call_id == a.id)
        ).all()
        assert sorted(ledger) == ["infra_failure", "infra_failure", "ok"]
    assert sleeps == [1.0, 2.0, 1.0, 2.0]  # exponential backoff between attempts only
    assert llm.n_calls == 3 + 3 + 1 + 0


def test_pause_resume_and_cancel(sf: sessionmaker[Session]) -> None:
    ds, _cfg, run = pilot_setup(sf)

    def pausing(call_no: int, req: StructuredRequest) -> LlmResponse:
        if call_no == 10:
            with sf.begin() as s:
                svc.pause_run(s, run)
        return ok_response(req=req)

    first = execute_run(
        sf, run, provider_factory=StubLlm(pausing), ledger=DbLedgerWriter(sf), settings=NO_SLEEP
    )
    assert (first.status, first.stopped_by, first.executed, first.remaining) == (
        "paused",
        "paused",
        10,
        80,
    )
    with sf.begin() as s:
        svc.resume_run(s, run, force=True)
    rest = StubLlm()
    assert (
        execute_run(sf, run, provider_factory=rest, ledger=DbLedgerWriter(sf)).status == "completed"
    )
    assert rest.n_calls == 80 and counts(sf, run) == {"terminal": 90}
    with pytest.raises(InvalidTransitionError), sf.begin() as s:
        svc.pause_run(s, run)

    cfg2 = make_config(sf, "E-cancel")
    run2 = make_run(sf, cfg2, ds)

    def cancelling(call_no: int, req: StructuredRequest) -> LlmResponse:
        if call_no == 5:
            with sf.begin() as s:
                svc.cancel_run(s, run2)
        return ok_response(req=req)

    res = execute_run(sf, run2, provider_factory=StubLlm(cancelling), ledger=DbLedgerWriter(sf))
    assert (res.status, res.executed) == ("cancelled", 5)
    assert counts(sf, run2) == {"terminal": 5, "pending": 85}  # rows are kept, never deleted


def test_ledger_hosted_spend_sums_all_purposes(sf: sessionmaker[Session]) -> None:
    ledger = DbLedgerWriter(sf)
    cfg = ModelConfig(provider="openai_compatible", model_id="m")
    assert ledger.hosted_spend_usd() == Decimal(0)
    for purpose, cost, hosted in (
        (CallPurpose.RESEARCH, "0.25", True),
        (CallPurpose.EXTRACTION, "0.50", True),
        (CallPurpose.CHAT, "0.125", True),
        (CallPurpose.RESEARCH, "9.0", False),  # local: never counts
    ):
        ledger.record(
            LedgerEntry(
                purpose=purpose,
                config=cfg,
                is_hosted=hosted,
                outcome="ok",
                cost_usd=Decimal(cost),
            )
        )
    assert ledger.hosted_spend_usd() == Decimal("0.875")


def test_hosted_requires_opt_in_and_budget_stop_leaves_run_incomplete(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    d = tmp_path / "hosted"
    shutil.copytree(PILOT_DIR, d)
    m = json.loads((d / "manifest.json").read_text())
    m["name"], m["hosted_use_permitted"] = "syn-hosted-pilot", True
    (d / "manifest.json").write_text(json.dumps(m))
    ds_nohost = load_dataset(sf)
    ds_host = load_dataset(sf, d)

    no_optin = make_config(sf, "H0", is_hosted=True, hosted_opt_in=False)
    with pytest.raises(RunRefusedError, match="hosted"), sf.begin() as s:
        svc.create_run(s, no_optin, ds_host, "pilot")
    opted = make_config(sf, "H1", is_hosted=True, hosted_opt_in=True, budget_cap_usd=Decimal("1"))
    with pytest.raises(RunRefusedError, match="hosted"), sf.begin() as s:
        svc.create_run(s, opted, ds_nohost, "pilot")
    run = make_run(sf, opted, ds_host)

    def script(call_no: int, req: StructuredRequest) -> LlmResponse:
        if call_no == 8:
            raise BudgetExceededError("cap reached")
        return ok_response(cost="0.01", req=req)

    llm = StubLlm(script, hosted=True)
    res = execute_run(sf, run, provider_factory=llm, ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    assert (res.status, res.stopped_by, res.executed) == ("incomplete", "budget", 7)
    assert counts(sf, run) == {"terminal": 7, "pending": 83}
    with sf() as s:
        refused = s.scalars(
            select(LlmCallLedger).where(LlmCallLedger.outcome == "budget_refused")
        ).all()
        assert len(refused) == 1 and refused[0].is_hosted
        spend = s.scalar(select(func.sum(LlmCallLedger.cost_usd)))
        assert spend == Decimal("0.07")
        call = s.scalars(select(ModelCall).where(ModelCall.status == "pending")).first()
        assert call and call.attempts in (0, 1)

    # a provider whose model does not match the config is refused before any call
    other = StubLlm(hosted=True, model_id="different")
    with sf.begin() as s:
        svc.resume_run(s, run, force=True)
    bad = execute_run(sf, run, provider_factory=other, ledger=DbLedgerWriter(sf))
    assert bad.status == "failed" and other.n_calls == 0


def test_provider_mismatch_fails_run(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    wrong = StubLlm(model_id="other-model")
    res = execute_run(sf, run, provider_factory=wrong, ledger=DbLedgerWriter(sf))
    assert res.status == "failed" and wrong.n_calls == 0
    with sf() as s:
        assert "does not match" in (s.get(ExperimentRun, run).failure_reason or "")  # type: ignore[union-attr]


# --- freeze + final run -----------------------------------------------------------------------


def final_dataset(sf: sessionmaker[Session], tmp_path: Path) -> Any:
    d = make_synthetic.write_dataset(tmp_path / "final", "syn-final", "final", 15, 15, "SYN-FINAL")
    return load_dataset(sf, d)


def test_final_run_requires_freeze_pilot_and_unique_final(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    pilot_ds = load_dataset(sf)
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "E1")

    with pytest.raises(RunRefusedError, match="not frozen"), sf.begin() as s:
        svc.create_run(s, cfg, final_ds, "final")
    with pytest.raises(RunRefusedError, match=r"pilot dataset|kind"), sf.begin() as s:
        svc.create_run(s, cfg, pilot_ds, "final")

    with pytest.raises(FreezeError, match="refused") as exc, sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(normalization_sha256="short", scoring_sha256="b" * 64))
    assert any("normalization_sha256" in d for d in exc.value.details)
    with pytest.raises(FreezeError, match="refused"), sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(**FREEZE_IN, dataset_id=pilot_ds))

    # pilot first (on the draft config), then freeze, then final
    pilot_run = make_run(sf, cfg, pilot_ds)
    with sf.begin() as s:
        frozen = freeze_config(
            s,
            cfg,
            FreezeInputs(
                **FREEZE_IN,
                normalization_version=NORMALIZATION_VERSION,
                dataset_id=final_ds,
                software_versions={"python": "3.12"},
            ),
        )
        manifest = frozen.freeze_manifest or {}
        assert frozen.status == "frozen" and len(frozen.freeze_sha256 or "") == 64
        assert manifest["dataset"]["planned_calls"] == 540
        assert "text" not in json.dumps(manifest).lower().replace("context", "")  # hashes only

    with pytest.raises(RunRefusedError, match="completed pilot"), sf.begin() as s:
        svc.create_run(s, cfg, final_ds, "final")
    execute_run(
        sf, pilot_run, provider_factory=StubLlm(), ledger=DbLedgerWriter(sf), settings=NO_SLEEP
    )

    final_run = make_run(sf, cfg, final_ds, "final")
    with sf() as s:
        assert s.get(ExperimentRun, final_run).planned_calls == 540  # type: ignore[union-attr]
    assert counts(sf, final_run) == {"pending": 540}
    llm = StubLlm()
    res = execute_run(
        sf, final_run, provider_factory=llm, ledger=DbLedgerWriter(sf), settings=NO_SLEEP
    )
    assert res.status == "completed" and llm.n_calls == 540
    assert counts(sf, final_run) == {"terminal": 540}

    # exactly one final run per frozen config: service refusal and DB partial unique index
    with pytest.raises(RunRefusedError, match="already exists"), sf.begin() as s:
        svc.create_run(s, cfg, final_ds, "final")
    with pytest.raises(IntegrityError, match="uq_experiment_run_one_final"), sf.begin() as s:
        s.add(ExperimentRun(config_id=cfg, dataset_id=final_ds, kind="final"))

    # execution order is not grouped by condition (AC-09.9), checked on the stored order
    with sf() as s:
        conds = s.scalars(
            select(SampleVariant.condition)
            .join(ModelCall, ModelCall.sample_variant_id == SampleVariant.id)
            .where(ModelCall.experiment_run_id == final_run)
            .order_by(ModelCall.order_position)
        ).all()
    assert conds != sorted(conds) and len(set(conds[:30])) > 1


def test_frozen_config_cannot_be_edited(sf: sessionmaker[Session], tmp_path: Path) -> None:
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "E2")
    with sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(**FREEZE_IN, dataset_id=final_ds))

    with pytest.raises(FrozenConfigError), sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(**FREEZE_IN))
    for stmt in (
        "UPDATE experiment_config SET prompt_version = 'v2'",
        "UPDATE experiment_config SET call_order_seed = 1",
        "UPDATE experiment_config SET prompt_template_text = '{}'::jsonb",
        "UPDATE experiment_config SET freeze_sha256 = repeat('0', 64)",
        "UPDATE experiment_config SET status = 'draft'",
        "DELETE FROM experiment_config",
    ):
        with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:
            s.execute(text(stmt))
    with pytest.raises(IntegrityError, match="frozen"), sf.begin() as s:  # ORM path too
        s.get(ExperimentConfig, cfg).params = {"temperature": 1.0}  # type: ignore[union-attr]
    # derived config is a new row; the original may only be marked superseded
    with sf.begin() as s:
        s.execute(text("UPDATE experiment_config SET status = 'superseded'"))
    derived = make_config(sf, "E2", prompt_version="v2", derived_from_id=cfg)
    with sf() as s:
        assert s.get(ExperimentConfig, derived).derived_from_id == cfg  # type: ignore[union-attr]


def test_verify_frozen_detects_changed_analysis_plan(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "E3")
    plan = tmp_path / "ANALYSIS_PLAN.md"
    plan.write_text("plan v1")
    with sf.begin() as s:
        freeze_config(
            s, cfg, FreezeInputs(**FREEZE_IN, dataset_id=final_ds, analysis_plan_path=plan)
        )
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        assert config
        assert verify_frozen(s, config, analysis_plan_path=plan) == []
        plan.write_text("plan v2")
        assert verify_frozen(s, config, analysis_plan_path=plan) == ["analysis_plan_sha256"]
    # default plan path differs from the tmp one: the real runner path refuses the final run
    with sf.begin() as s:
        assert verify_frozen(s, s.get(ExperimentConfig, cfg))  # type: ignore[arg-type]


def test_freeze_with_real_analysis_plan_roundtrips(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "E4", params={**PARAMS, "max_output_tokens": 1024})
    with sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(**FREEZE_IN, dataset_id=final_ds))
    with sf() as s:
        assert verify_frozen(s, s.get(ExperimentConfig, cfg)) == []  # type: ignore[arg-type]
