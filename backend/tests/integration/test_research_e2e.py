"""End to end through the CLI: import -> validate -> freeze -> run (scripted mock) -> score ->
analyze -> export, on the synthetic pilot fixture (5 samples x 6 conditions x 3 reps = 90)."""

import csv
import json
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import (
    AnalysisRun,
    ExperimentConfig,
    FieldScore,
    GoldLabel,
    ModelCall,
    ResearchSample,
)
from qurylys.evaluation.export import COLUMNS
from qurylys.inference.base import FailureKind, LlmCallError, LlmResponse, ModelConfig
from qurylys.inference.base import StructuredRequest as Req
from qurylys.research.cli import main
from qurylys.research.scoring_stage import score_run

pytestmark = pytest.mark.integration

PILOT_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "research" / "synthetic_pilot_v1"
TABLES = (
    "analysis_run, field_score, llm_call_ledger, model_call, experiment_run, experiment_config,"
    " gold_label, gold_line, sample_variant, research_sample, research_dataset,"
    " glossary_term, glossary"
)
HEAD = re.compile(r"(contract|boq) sample (\d+) condition (\w+)")


def contract_answer(i: int) -> dict[str, str]:
    return {
        "contract_number": f"SYN-{i:03d}",
        "contract_date": f"2026-01-{(i % 27) + 1:02d}",
        "customer": f"Тест-Заказчик {i}",
        "contractor": f"Тест-Подрядчик {i}",
        "total_amount": str(1000 * (i + 1)),
        "currency": "KZT",
        "completion_deadline": "90 календарных дней",
    }


def boq_answer(quantity_override: dict[int, str | None] | None = None) -> dict[str, Any]:
    over = quantity_override or {}
    return {
        "lines": [
            {
                "item_code": str(n),
                "description": f"Тестовая работа {n}",
                "unit": "м2",
                "quantity": over.get(n, str(n * 10)),
                "unit_price": "100",
                "line_total": str(n * 1000),
            }
            for n in range(1, 6)
        ]
    }


class ScriptedLlm:
    """Deterministic mix keyed by (doc, sample, condition, repetition seen so far).

    Used as a provider factory: `llm(cfg)` binds the exact frozen invocation config."""

    def __init__(self) -> None:
        self.seen: Counter[tuple[str, int, str]] = Counter()
        self.cfg = ModelConfig(provider="mock", model_id="mock-1")
        self.seeds: set[int | None] = set()

    def __call__(self, cfg: ModelConfig) -> "ScriptedLlm":
        self.cfg = cfg
        self.seeds.add(cfg.seed)
        return self

    @property
    def config(self) -> ModelConfig:
        return self.cfg

    @property
    def is_hosted(self) -> bool:
        return False

    def complete_structured(self, request: Req) -> LlmResponse:
        m = HEAD.search(request.user)
        assert m, request.user[:200]
        doc, i, cond = m.group(1), int(m.group(2)), m.group(3)
        rep = self.seen[(doc, i, cond)]
        self.seen[(doc, i, cond)] += 1
        raw = self.answer(doc, i, cond, rep)
        return LlmResponse(
            raw_text=raw,
            parsed=_try_json(raw),
            parse_error=None,
            finish_reason="stop",
            input_tokens=10,
            output_tokens=5,
            latency_ms=1,
        )

    def answer(self, doc: str, i: int, cond: str, rep: int) -> str:
        if doc == "contract":
            ans = contract_answer(i)
            if cond == "KZ_VARIANT" and i == 0:
                if rep == 0:
                    return "not json {"
                if rep in (1, 2, 3):  # one call, 3 failed infra attempts
                    raise LlmCallError("mock: timeout", kind=FailureKind.INFRA)
            if cond == "MIXED_STANDARD":
                ans["contract_number"] = "WRONG-1"  # wrong
                del ans["total_amount"]  # missing
            return json.dumps(ans, ensure_ascii=False)
        if cond == "RU_VARIANT":
            return json.dumps(boq_answer({n: None for n in range(1, 6)}))  # all quantities missing
        if cond == "KZ_STANDARD":
            return json.dumps(boq_answer({1: "999"}))  # one wrong quantity
        return json.dumps(boq_answer())


def _try_json(raw: str) -> dict[str, Any] | None:
    try:
        v = json.loads(raw)
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


@pytest.fixture
def sf(engine: Engine) -> Iterator[sessionmaker[Session]]:
    with engine.begin() as conn:
        # throwaway DB: bypass the research TRUNCATE guards (superuser only)
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(text(f"TRUNCATE {TABLES} CASCADE"))
    yield sessionmaker(bind=engine, expire_on_commit=False)


def cli(
    capsys: pytest.CaptureFixture[str], sf: sessionmaker[Session], *argv: str, **kw: Any
) -> Any:
    capsys.readouterr()
    code = main(list(argv), session_factory=sf, **kw)
    out = capsys.readouterr().out
    assert code == 0, (argv, out)
    return json.loads(out) if out.strip() else None


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_pilot_end_to_end(
    sf: sessionmaker[Session], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    ds = cli(capsys, sf, "import-dataset", str(PILOT_DIR))
    assert ds["kind"] == "pilot"

    # The fixture has one A/B disagreement (contract_number of C00), adjudicated in the fixture.
    with sf() as s:
        sample = s.scalar(select(ResearchSample).where(ResearchSample.source_doc_ref.like("%-C00")))
        assert sample is not None
        assert s.scalar(
            select(func.count()).where(
                GoldLabel.sample_id == sample.id, GoldLabel.role == "adjudicator"
            )
        )
    report = cli(capsys, sf, "validate", "synthetic-pilot")
    assert report["ok"] and report["counts"] == {"boq": 3, "contract": 2}

    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "name": "E-e2e",
                "provider": "mock",
                "model_id": "mock-1",
                "bootstrap_resamples": 200,
                "params": {
                    "max_output_tokens": 512,
                    "retry": {"max_attempts": 3, "backoff_base_s": 0.0},
                },
            }
        )
    )
    config_id = cli(capsys, sf, "freeze", str(cfg_file))["config_id"]
    with sf() as s:
        cfg = s.get(ExperimentConfig, config_id)
        assert cfg is not None and cfg.status == "frozen" and cfg.freeze_sha256
        assert "untrusted" in cfg.prompt_template_text["contract"]["system"]

    dry = cli(
        capsys, sf, "run", config_id, "--kind", "pilot", "--provider", "mock",
        "--dataset", "synthetic-pilot", "--dry-run",
    )  # fmt: skip
    assert dry["planned_calls"] == 90 and dry["est_cost"] == "price not configured"
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(ModelCall)) == 0  # dry run wrote nothing

    llm = ScriptedLlm()
    run = cli(
        capsys, sf, "run", config_id, "--kind", "pilot", "--provider", "mock",
        "--dataset", "synthetic-pilot",
        provider_override=lambda _cfg: llm,
    )  # fmt: skip
    run_id = run["run_id"]
    assert run["status"] == "completed" and run["executed"] == 90 and run["remaining"] == 0
    status = cli(capsys, sf, "status", run_id)
    assert status["by_status"]["terminal"] == 90
    assert status["by_outcome"] == {"ok": 88, "invalid_json": 1, "infra_failure": 1}
    with sf() as s:  # per-call seeds model_seed + r reached the provider (review #7)
        cfg_row = s.get(ExperimentConfig, config_id)
        assert cfg_row is not None
        assert llm.seeds == {cfg_row.model_seed + r for r in range(3)}

    # score: complete denominators incl. the invalid_json and infra_failure calls
    scored = cli(capsys, sf, "score", run_id)
    # 36 contract calls x 7 + 54 BoQ calls x 5 lines x 6 fields (incl. description)
    assert scored["calls"] == 90 and scored["units_written"] == 1872
    assert cli(capsys, sf, "score", run_id)["units_written"] == 0  # idempotent
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(FieldScore)) == 1872
        per_call = Counter(
            s.execute(
                select(ModelCall.id, func.count())
                .join(FieldScore, FieldScore.model_call_id == ModelCall.id)
                .group_by(ModelCall.id)
            ).all()
        )
        assert sorted({n for _, n in per_call}) == [7, 30]
        cats = dict(
            s.execute(
                select(FieldScore.error_category, func.count()).group_by(FieldScore.error_category)
            ).all()
        )
    assert cats["invalid_json"] == 7 and cats["infra_failure"] == 7
    assert cats["hallucinated"] == 6 + 9  # WRONG-1 in 6 MIXED_S contracts; "999" in 9 boq calls
    assert cats["missing"] == 6 + 45  # total_amount x6; quantity x5 in 9 RU_V boq calls
    assert sum(cats.values()) == 1872

    # analyze + export
    out1, out2, out3 = tmp_path / "a1", tmp_path / "a2", tmp_path / "ex"
    # a pilot run is analysed only with --pilot (review #25), labelled and never confirmatory
    assert main(["analyze", run_id, "--out-dir", str(out1)], session_factory=sf) == 1
    a1 = cli(capsys, sf, "analyze", run_id, "--pilot", "--out-dir", str(out1))
    assert len(a1["analysis_run_ids"]) == 2 and not a1["warnings"] and a1["is_pilot"]
    cli(capsys, sf, "analyze", run_id, "--pilot", "--out-dir", str(out2))
    cli(capsys, sf, "export", run_id, "--pilot", "--out-dir", str(out3))
    with sf() as s:
        runs = s.scalars(select(AnalysisRun)).all()
        assert len(runs) == 4  # export does not persist
        assert {r.variant for r in runs} == {"ALL", "EXCL_INFRA"}
        assert runs[0].bootstrap_resamples == 200 and runs[0].analysis_plan_sha256
        assert runs[0].code_commit

    for name, cols in COLUMNS.items():
        a, b, c = (d / name for d in (out1, out2, out3))
        assert a.read_text("utf-8").splitlines()[0] == ",".join(cols)
        assert a.read_bytes() == b.read_bytes() == c.read_bytes(), name
    assert (out1 / "manifest.json").read_bytes() == (out2 / "manifest.json").read_bytes()
    manifest = json.loads((out1 / "manifest.json").read_text("utf-8"))
    assert manifest["analysis_kind"] == "pilot" and manifest["label"].startswith("PILOT")
    decisions = {
        r["decision"] for r in read_csv(out1 / "contrasts.csv") if r["family"] == "primary"
    }
    assert decisions == {"pilot_not_confirmatory"}
    assert manifest["row_counts"]["calls.csv"] == 90
    assert manifest["row_counts"]["field_scores.csv"] == 1872
    assert read_csv(out1 / "condition_accuracy.csv")[0].keys() == {
        "analysis_variant", "doc_type", "condition", "field_name", "n_docs", "accuracy",
        "ci_low", "ci_high",
    }  # fmt: skip

    # hand check (contract, macro over 7 fields, 2 documents)
    acc = {
        (r["analysis_variant"], r["doc_type"], r["condition"], r["field_name"]): r
        for r in read_csv(out1 / "condition_accuracy.csv")
    }

    def cell(variant: str, doc: str, cond: str, field: str = "__macro__") -> float:
        return float(acc[(variant, doc, cond, field)]["accuracy"])

    assert cell("ALL", "contract", "RU_S") == 1.0  # always perfect
    assert cell("ALL", "contract", "MIX_S") == pytest.approx(
        5 / 7, abs=1e-9
    )  # 2 of 7 wrong/missing
    assert cell("ALL", "contract", "MIX_S", "contract_number") == 0.0
    assert cell("ALL", "contract", "MIX_S", "total_amount") == 0.0
    assert cell("ALL", "contract", "MIX_S", "currency") == 1.0
    # KZ_V: doc0 reps = invalid(0), infra(0), ok(1) -> 1/3; doc1 = 1 -> mean 2/3
    assert cell("ALL", "contract", "KZ_V") == pytest.approx(2 / 3, abs=1e-9)
    # EXCL_INFRA drops only the infra call: doc0 = (0 + 1)/2 -> mean 0.75
    assert cell("EXCL_INFRA", "contract", "KZ_V") == pytest.approx(0.75, abs=1e-9)
    # BoQ (6 primary fields incl. description, D32): RU_V quantities all missing -> 5/6
    assert cell("ALL", "boq", "RU_V") == pytest.approx(5 / 6, abs=1e-9)
    # KZ_S: one of five quantities wrong -> quantity 0.8, other five fields 1 -> 5.8/6
    assert cell("ALL", "boq", "KZ_S") == pytest.approx(5.8 / 6, abs=1e-9)
    assert cell("ALL", "boq", "RU_S") == 1.0
    assert cell("ALL", "boq", "RU_V", "description") == 1.0
    # Sensitivity (description-excluded 5-field macro): RU_V (4 + 0)/5 ; KZ_S 4.8/5
    assert cell("ALL_BOQ5", "boq", "RU_V") == pytest.approx(0.8, abs=1e-9)
    assert cell("ALL_BOQ5", "boq", "KZ_S") == pytest.approx(0.96, abs=1e-9)
    assert cell("ALL_BOQ5", "boq", "RU_S") == 1.0
    assert ("ALL_BOQ5", "contract", "RU_S", "__macro__") not in acc  # BoQ only
    assert ("ALL_BOQ5", "boq", "RU_V", "quantity") not in acc  # macro layer only
    fam = {
        (r["analysis_variant"], r["contrast_id"]): r["family"]
        for r in read_csv(out1 / "contrasts.csv")
        if r["doc_type"] == "boq" and r["field_name"] == "__macro__"
    }
    assert fam[("ALL", "S1")] == "primary" and fam[("ALL", "C1")] == "secondary"
    assert fam[("ALL_BOQ5", "S1")] == "sensitivity" and fam[("ALL", "X1")] == "exploratory"

    cat = [
        r for r in read_csv(out1 / "error_categories.csv")
        if (r["doc_type"], r["condition"], r["field_name"]) == ("contract", "KZ_V", "__all__")
    ]  # fmt: skip
    counts = {r["error_category"]: int(r["count"]) for r in cat}
    assert counts["invalid_json"] == 7 and counts["infra_failure"] == 7
    assert {r["denominator"] for r in cat} == {"42"}  # 2 docs * 3 reps * 7 fields
    assert len(read_csv(out1 / "boq_spurious_lines.csv")) == 54

    # re-scoring directly through the API is also a no-op
    assert score_run(sf, run_id).units_written == 0
