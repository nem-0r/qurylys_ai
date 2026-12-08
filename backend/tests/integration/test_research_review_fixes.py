# ruff: noqa: F811  (the `sf` fixture is re-exported from test_research_pipeline)
"""Regression tests for the Codex research review (CODEX_REVIEW_research.md), against Postgres.

Each test reproduces the reviewer's failure scenario #N and asserts the fixed behaviour.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from test_research_pipeline import (  # noqa: F401  (fixture re-exports)
    NO_SLEEP,
    PARAMS,
    PILOT_DIR,
    SimulatedCrash,
    StubLlm,
    counts,
    final_dataset,
    load_dataset,
    make_config,
    make_run,
    make_synthetic,
    ok_response,
    pilot_setup,
    sf,
)

from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    LlmCallLedger,
    ModelCall,
    ResearchDataset,
    SampleVariant,
)
from qurylys.evaluation import codehash
from qurylys.inference.base import LlmCallError, LlmResponse, StructuredRequest
from qurylys.research import experiments as svc
from qurylys.research import runner as runner_mod
from qurylys.research.analysis import run_analysis
from qurylys.research.dataset import (
    dataset_content_hash,
    freeze_dataset,
    import_dataset,
    validate_dataset,
)
from qurylys.research.errors import DatasetValidationError, FreezeError, RunRefusedError
from qurylys.research.experiments import ORPHAN_NOTE
from qurylys.research.freeze import FreezeInputs, freeze_config, verify_frozen
from qurylys.research.gold import gold_set_sha256
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.runner import RunnerSettings, execute_call, execute_run
from qurylys.research.scoring_stage import score_run

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2]


def _write(tmp: Path, name: str, kind: str = "final", nc: int = 15, nb: int = 15) -> Path:
    return make_synthetic.write_dataset(tmp / name, name, kind, nc, nb, f"SYN-{name.upper()}")


def _edit(d: Path, fn: Any) -> Path:
    m = json.loads((d / "manifest.json").read_text())
    fn(m)
    (d / "manifest.json").write_text(json.dumps(m, ensure_ascii=False))
    return d


def _codes(sf: sessionmaker[Session], ds: Any) -> set[str]:
    with sf() as s:
        return {i.code for i in validate_dataset(s, ds).issues}


# --- #1 / #9 gold hash ---------------------------------------------------------------------


def test_review1_condition_specific_and_invariant_labels_freeze(
    sf: sessionmaker[Session],
) -> None:
    # the pilot fixture mixes invariant labels (condition None) and BoQ descriptions labelled
    # per condition: the old sorted() compared None with str and crashed the freeze.
    ds = load_dataset(sf, freeze=False)
    with sf.begin() as s:
        h1 = gold_set_sha256(s, ds)
        freeze_dataset(s, ds)
        assert gold_set_sha256(s, ds) == h1 and len(h1) == 64


def test_review9_gold_hash_covers_accepted_forms_and_line_order(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    def ids(name: str, fn: Any = None) -> Any:
        d = shutil.copytree(PILOT_DIR, tmp_path / name)
        _edit(d, lambda m: (m.__setitem__("name", name), fn and fn(m)))
        with sf.begin() as s:
            return import_dataset(s, d).id

    def forms(m: dict[str, Any]) -> None:
        for lab in m["samples"][0]["gold_labels"]:
            if lab["field_name"] == "customer":
                lab["accepted_forms"] = ["тест-заказчик 0", "тест-тапсырыс 0"]

    def order(m: dict[str, Any]) -> None:
        boq = next(x for x in m["samples"] if x["doc_type"] == "boq")
        a, b = boq["gold_lines"][0], boq["gold_lines"][1]
        a["row_order"], b["row_order"] = b["row_order"], a["row_order"]

    base, same, f, o = ids("g-base"), ids("g-same"), ids("g-forms", forms), ids("g-order", order)
    with sf() as s:
        h = {k: gold_set_sha256(s, v) for k, v in (("b", base), ("s", same), ("f", f), ("o", o))}
    assert h["b"] == h["s"]  # deterministic, independent of ids and creation
    assert h["f"] != h["b"] and h["o"] != h["b"]


# --- #4 / #16 / #17 / #10 dataset validation -------------------------------------------------


def test_review4_incomplete_or_unresolved_gold_blocks_freeze(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    def broken(m: dict[str, Any]) -> None:
        s0, s1 = m["samples"][0], m["samples"][1]
        s0["gold_labels"] = [x for x in s0["gold_labels"] if x["field_name"] != "currency"]
        for lab in s1["gold_labels"]:
            if lab["field_name"] == "contract_date" and lab["role"] == "B":
                lab["canonical_value"] = "2026-02-02"  # A/B conflict, no adjudication

    ds = load_dataset(sf, _edit(_write(tmp_path, "g4"), broken), freeze=False)
    with sf() as s:
        issues = validate_dataset(s, ds).issues
    msgs = {(i.code, i.sample_ref, i.message) for i in issues}
    assert any(c == "missing_gold_unit" and "currency" in m for c, _, m in msgs)
    assert any(c == "unresolved_gold" and "contract_date" in m for c, _, m in msgs)
    with pytest.raises(DatasetValidationError), sf.begin() as s:
        freeze_dataset(s, ds)


def test_review16_unchecked_or_violated_invariants_block_freeze(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    d = _write(tmp_path, "g16")
    _edit(
        d,
        lambda m: m["samples"][0]["variants"]["RU_VARIANT"].__setitem__("invariants_passed", None),
    )
    kz = d / "texts" / "SYN-G16-C01.KZ_STANDARD.txt"
    kz.write_text(kz.read_text().replace("Цена: 2000", "Цена: 2001"), encoding="utf-8")
    ds = load_dataset(sf, d, freeze=False)
    with sf() as s:
        issues = validate_dataset(s, ds).issues
    assert any(i.code == "invariants_failed" and "not checked" in i.message for i in issues)
    bad = [i for i in issues if i.code == "invariant_value_missing"]
    assert bad and all("KZ_STANDARD" in i.message and "total_amount" in i.message for i in bad)


def test_review17_agreement_below_threshold_blocks_final_freeze(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    def disagree(m: dict[str, Any]) -> None:
        for sample in m["samples"][:13]:  # 13 of 15 contracts: A/B disagree, all adjudicated
            for lab in list(sample["gold_labels"]):
                if lab["field_name"] == "contract_number" and lab["role"] == "B":
                    lab["canonical_value"] = lab["raw_value"] = lab["canonical_value"] + "-X"
                    sample["gold_labels"].append(
                        {**lab, "role": "adjudicator", "annotator": "adj",
                         "canonical_value": lab["canonical_value"][:-2],
                         "raw_value": lab["canonical_value"][:-2], "rationale": "clause 1"}
                    )  # fmt: skip

    ds = load_dataset(sf, _edit(_write(tmp_path, "g17"), disagree), freeze=False)
    with sf() as s:
        report = validate_dataset(s, ds)
    assert report.agreement["contract_number"].percent == pytest.approx(2 / 15)
    assert [i.code for i in report.issues] == ["agreement_below_threshold"]
    assert "contract_number" in report.issues[0].message
    with pytest.raises(DatasetValidationError), sf.begin() as s:
        freeze_dataset(s, ds)


def test_review10_stale_text_hash_detected_and_not_trusted(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    ds = load_dataset(sf, _write(tmp_path, "g10"), freeze=False)
    with sf() as s:
        before = dataset_content_hash(s, ds)
    with sf.begin() as s:  # draft dataset: edit the text, keep the stale digest
        vid = s.scalars(select(SampleVariant.id).limit(1)).one()
        s.execute(
            update(SampleVariant).where(SampleVariant.id == vid).values(text="[SYNTHETIC] edited")
        )
    with sf() as s:
        assert "text_hash_mismatch" in {i.code for i in validate_dataset(s, ds).issues}
        assert dataset_content_hash(s, ds) != before  # recomputed from the stored text


# --- #3 / #24 freeze ---------------------------------------------------------------------------


def test_review3_verify_frozen_recomputes_code_hashes(
    sf: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "R3")
    with sf.begin() as s:
        config = freeze_config(
            s, cfg, FreezeInputs(dataset_id=final_ds, protocol_profile="product_default")
        )
        code = (config.freeze_manifest or {})["code"]
        assert "qurylys/evaluation/scoring.py" in code["files"]
        assert "qurylys/research/prompts/v1.py" in code["files"]
    with sf() as s:
        assert verify_frozen(s, s.get(ExperimentConfig, cfg)) == []  # type: ignore[arg-type]

    real = codehash.source_sha256

    def changed(rel: str) -> str:  # simulate an edit of scoring and aggregation logic
        return "f" * 64 if rel.endswith(("scoring.py", "aggregate.py")) else real(rel)

    monkeypatch.setattr(codehash, "source_sha256", changed)
    with sf() as s:
        diffs = verify_frozen(s, s.get(ExperimentConfig, cfg))  # type: ignore[arg-type]
    assert "scoring_sha256" in diffs
    assert "code:qurylys/evaluation/scoring.py" in diffs
    assert "code:qurylys/evaluation/aggregate.py" in diffs
    with pytest.raises(FreezeError, match="refused"), sf.begin() as s:  # stale caller hash
        freeze_config(
            s,
            make_config(sf, "R3b"),
            FreezeInputs(
                scoring_sha256="0" * 64, dataset_id=final_ds, protocol_profile="product_default"
            ),
        )


def test_review24_mutable_model_alias_refused_at_freeze(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    final_ds = final_dataset(sf, tmp_path)
    latest = make_config(sf, "R24", provider="ollama", model_id="qwen3:latest")
    with pytest.raises(FreezeError) as exc, sf.begin() as s:
        freeze_config(
            s, latest, FreezeInputs(dataset_id=final_ds, protocol_profile="product_default")
        )
    assert any("model_digest" in d for d in exc.value.details)
    hosted = make_config(sf, "R24h", provider="openai_compatible", model_id="gpt-mini")
    with pytest.raises(FreezeError) as exc, sf.begin() as s:
        freeze_config(
            s, hosted, FreezeInputs(dataset_id=final_ds, protocol_profile="product_default")
        )
    assert any("mutable alias" in d for d in exc.value.details)
    pinned = make_config(
        sf, "R24p", provider="ollama", model_id="qwen3:latest", model_digest="sha256:" + "a" * 64
    )
    with sf.begin() as s:
        assert (
            freeze_config(
                s, pinned, FreezeInputs(dataset_id=final_ds, protocol_profile="product_default")
            ).status
            == "frozen"
        )
    implicit = make_config(sf, "R24i", params={"temperature": 0.0})  # implicit defaults
    with pytest.raises(FreezeError) as exc, sf.begin() as s:
        freeze_config(
            s, implicit, FreezeInputs(dataset_id=final_ds, protocol_profile="product_default")
        )
    assert any("max_output_tokens" in d for d in exc.value.details)


# --- #6 / #7 invocation --------------------------------------------------------------------


def test_review6_provider_ignoring_frozen_params_is_refused(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    hot = StubLlm(override={"temperature": 0.7})
    res = execute_run(sf, run, provider_factory=hot, ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    assert res.status == "failed" and hot.n_calls == 0
    with sf() as s:
        assert "temperature" in (s.get(ExperimentRun, run).failure_reason or "")  # type: ignore[union-attr]
    assert counts(sf, run) == {"pending": 90}


def test_review7_each_call_receives_model_seed_plus_repetition(sf: sessionmaker[Session]) -> None:
    _ds, cfg, run = pilot_setup(sf)
    llm = StubLlm()
    execute_run(sf, run, provider_factory=llm, ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    with sf() as s:
        config = s.get(ExperimentConfig, cfg)
        assert config
        assert set(llm.seeds) == {config.model_seed + r for r in range(3)}
        pairs = s.execute(
            select(ModelCall.model_seed_used, LlmCallLedger.config["seed"].as_string()).join(
                LlmCallLedger, LlmCallLedger.model_call_id == ModelCall.id
            )
        ).all()
        assert len(pairs) == 90 and all(str(a) == b for a, b in pairs)  # recorded seed


# --- #2 / #8 / #21 runner fencing, atomic finish, retry budget ------------------------------


def _config(sf: sessionmaker[Session], cfg_id: Any) -> ExperimentConfig:
    with sf() as s:
        config = s.get(ExperimentConfig, cfg_id)
        assert config is not None
        s.expunge_all()
        return config


def test_review2_stale_worker_cannot_finish_a_reclaimed_call(sf: sessionmaker[Session]) -> None:
    _ds, cfg, run = pilot_setup(sf)
    config = _config(sf, cfg)
    ledger = DbLedgerWriter(sf)
    b_llm = StubLlm(lambda _n, req: _marked("B", req))

    def worker_a(_n: int, req: StructuredRequest) -> LlmResponse:
        with sf() as s:
            cid = s.scalars(select(ModelCall.id).where(ModelCall.status == "started")).one()
        with sf.begin() as s:  # operator resumes while A's request is in flight
            svc.resume_run(s, run, force=True)
        execute_call(sf, cid, config, provider_factory=b_llm, ledger=ledger, settings=NO_SLEEP)
        return _marked("A", req)

    a_llm = StubLlm(worker_a)
    execute_run(sf, run, provider_factory=a_llm, ledger=ledger, settings=NO_SLEEP, max_calls=1)
    with sf() as s:
        call = s.scalars(select(ModelCall).where(ModelCall.status == "terminal")).one()
        assert '"B"' in (call.raw_text or "") and call.attempts == 2
        rows = s.scalars(
            select(LlmCallLedger)
            .where(LlmCallLedger.model_call_id == call.id)
            .order_by(LlmCallLedger.created_at)
        ).all()
    errors = [r.error or "" for r in rows]
    assert len(rows) == 3  # A's orphaned attempt placeholder, B's result, A's stale result
    assert errors[0] == ORPHAN_NOTE
    assert rows[1].outcome == "ok" and rows[1].attempt_no == 2
    assert errors[2].startswith("stale claim") and rows[2].attempt_no == 1


def _marked(tag: str, req: StructuredRequest) -> LlmResponse:
    body = {"lines": [{"item_code": tag}]} if req.schema_name == "boq" else {"contract_number": tag}
    raw = json.dumps(body)
    return LlmResponse(raw_text=raw, parsed=body, finish_reason="stop", latency_ms=1)


def test_review8_crash_before_commit_keeps_attempt_and_recorded_failure_is_final(
    sf: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    ledger = DbLedgerWriter(sf)
    bad = StubLlm(lambda _n, _r: LlmResponse(raw_text="not json", latency_ms=1))
    real = runner_mod._mark_terminal
    crashed: list[bool] = []

    def crash_once(s: Session, claim: Any, values: dict[str, Any]) -> bool:
        if not crashed:
            crashed.append(True)
            raise SimulatedCrash
        return real(s, claim, values)

    monkeypatch.setattr(runner_mod, "_mark_terminal", crash_once)
    with pytest.raises(SimulatedCrash):  # worker dies after the response, before the commit
        execute_run(sf, run, provider_factory=bad, ledger=ledger, settings=NO_SLEEP, max_calls=1)
    with sf() as s:
        call = s.scalars(select(ModelCall).where(ModelCall.status == "started")).one()
        assert call.attempts == 1  # persisted before the request
        assert not s.scalar(select(func.count()).where(LlmCallLedger.model_call_id == call.id))
    with sf.begin() as s:
        svc.resume_run(s, run, force=True)
    execute_run(sf, run, provider_factory=bad, ledger=ledger, settings=NO_SLEEP, max_calls=1)
    with sf() as s:
        call = s.get(ModelCall, call.id)  # type: ignore[assignment]
        assert call.status == "terminal" and call.outcome == "invalid_json" and call.attempts == 2
        outcomes = s.scalars(
            select(LlmCallLedger.error).where(LlmCallLedger.model_call_id == call.id)
        ).all()
        assert ORPHAN_NOTE in outcomes and len(outcomes) == 2  # the lost attempt is accounted
    # a recorded model failure is terminal: resume never asks the model again
    with sf.begin() as s:
        svc.pause_run(s, run)
        svc.resume_run(s, run, force=True)
    again = StubLlm()
    execute_run(sf, run, provider_factory=again, ledger=ledger, settings=NO_SLEEP)
    with sf() as s:
        assert s.get(ModelCall, call.id).outcome == "invalid_json"  # type: ignore[union-attr]
    assert again.n_calls == 89


def test_review21_resume_does_not_reset_the_retry_budget(sf: sessionmaker[Session]) -> None:
    _ds, _cfg, run = pilot_setup(sf)
    ledger = DbLedgerWriter(sf)
    sleeps: list[float] = []

    def die_on_second_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise SimulatedCrash

    def infra(_n: int, _r: StructuredRequest) -> LlmResponse:
        raise LlmCallError("timeout")

    first = StubLlm(infra)
    with pytest.raises(SimulatedCrash):
        execute_run(
            sf, run, provider_factory=first, ledger=ledger,
            settings=RunnerSettings(sleep=die_on_second_sleep), max_calls=1,
        )  # fmt: skip
    assert first.n_calls == 2
    with sf.begin() as s:
        svc.resume_run(s, run, force=True)
    second = StubLlm(infra)
    execute_run(sf, run, provider_factory=second, ledger=ledger, settings=NO_SLEEP, max_calls=1)
    assert second.n_calls == 1  # 3 attempts in total under the frozen 3-attempt policy
    with sf() as s:
        call = s.scalars(select(ModelCall).where(ModelCall.status == "terminal")).one()
        assert (call.outcome, call.attempts) == ("infra_failure", 3)


# --- #25 analysis gating ---------------------------------------------------------------------


def test_review25_pilot_analysis_needs_flag_and_final_needs_intact_freeze(
    sf: sessionmaker[Session], tmp_path: Path
) -> None:
    pilot_ds = load_dataset(sf)
    final_ds = final_dataset(sf, tmp_path)
    cfg = make_config(sf, "R25")
    pilot = make_run(sf, cfg, pilot_ds)
    execute_run(sf, pilot, provider_factory=StubLlm(), ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    score_run(sf, pilot)
    with pytest.raises(RunRefusedError, match="pilot"):
        run_analysis(sf, pilot, out_dir=tmp_path / "p0", persist=False, bootstrap_resamples=100)
    out = run_analysis(
        sf, pilot, out_dir=tmp_path / "p1", persist=False, bootstrap_resamples=100, pilot=True
    )
    assert out.is_pilot and out.manifest["analysis_kind"] == "pilot"

    with sf.begin() as s:
        freeze_config(s, cfg, FreezeInputs(dataset_id=final_ds, protocol_profile="product_default"))
    final = make_run(sf, cfg, final_ds, "final")
    execute_run(sf, final, provider_factory=StubLlm(), ledger=DbLedgerWriter(sf), settings=NO_SLEEP)
    score_run(sf, final)
    other_plan = tmp_path / "PLAN.md"
    other_plan.write_text("edited plan")
    with pytest.raises(RunRefusedError) as exc:
        run_analysis(
            sf, final, out_dir=tmp_path / "f0", persist=False, analysis_plan_path=other_plan
        )
    assert any("analysis_plan_sha256" in d for d in exc.value.details)
    with pytest.raises(RunRefusedError, match="final run"):
        run_analysis(sf, final, out_dir=tmp_path / "f1", persist=False, pilot=True)
    done = run_analysis(sf, final, out_dir=tmp_path / "f2", persist=False, bootstrap_resamples=100)
    assert not done.is_pilot and done.manifest["analysis_kind"] == "final"


# --- coordinator item A: CLI entry point in a fresh process ----------------------------------


def test_cli_run_mock_in_fresh_subprocess(
    sf: sessionmaker[Session], engine: Engine, tmp_path: Path
) -> None:
    env = {
        **os.environ,
        "QURYLYS_DATABASE_URL": engine.url.render_as_string(hide_password=False),
    }

    def cli(*argv: str) -> dict[str, Any]:
        done = subprocess.run(
            [sys.executable, "-m", "qurylys.research.cli", *argv],
            cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        assert done.returncode == 0, done.stderr[-2000:]
        out: dict[str, Any] = json.loads(done.stdout)
        return out

    cli("import-dataset", str(PILOT_DIR))
    spec = tmp_path / "cfg.json"
    spec.write_text(json.dumps({"name": "E-sub", "provider": "mock", "model_id": "mock-1"}))
    config_id = cli("freeze", str(spec))["config_id"]
    run = cli(
        "run", config_id, "--kind", "pilot", "--provider", "mock", "--dataset", "synthetic-pilot"
    )
    assert run["status"] == "completed" and run["executed"] == 90
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(LlmCallLedger)) == 90
        assert s.scalar(select(ResearchDataset.kind)) == "pilot"
