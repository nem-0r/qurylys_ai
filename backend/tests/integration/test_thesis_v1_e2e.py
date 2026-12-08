"""END-TO-END thesis protocol (thesis_v1, Path A) on SYNTHETIC data with the offline mock.

ALL DATA IS SYNTHETIC (tests/fixtures/thesis_v1_synthetic/builder.py): 30 final excerpts
(15 contract + 15 BoQ, 30 distinct source documents, 3 projects / 2 templates per doc type)
and a separate 5-excerpt pilot, each with six condition texts built from a synthetic glossary.
No real model, network or document is used; nothing here is a research result.

Chain (operator CLI, the same entry points the real run uses): import -> validate
(thesis_v1, zero issues) -> freeze (thesis_v1, T=0, 3 runs, B=2000) -> pilot run (90 calls)
-> final run (540 calls) with a scripted mock provider (``inference.mock.MockLlm`` answers:
correct for STANDARD, planted errors in some VARIANT fields, plus invalid-JSON / schema /
service failures) -> score -> analyze (x2) -> export -> thesis_report Tables 1-5.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import fmean
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import (
    AnalysisRun,
    ExperimentConfig,
    ExperimentRun,
    LlmCallLedger,
    ModelCall,
    ResearchDataset,
    SampleVariant,
)
from qurylys.evaluation.export import COLUMNS
from qurylys.inference.base import LlmResponse, ModelConfig, StructuredRequest
from qurylys.inference.mock import MockLlm, timeout_error
from qurylys.research import thesis_report
from qurylys.research.cli import main
from qurylys.research.dataset import load_variant_refs
from qurylys.research.freeze import code_block, verify_frozen
from qurylys.research.plan import build_call_plan, plan_sha256
from qurylys.research.protocol import (
    THESIS_ERROR_LABELS,
    THESIS_V1,
    unadjusted_ci_decision,
)

pytestmark = pytest.mark.integration

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "thesis_v1_synthetic" / "builder.py"
_spec = importlib.util.spec_from_file_location("thesis_v1_synthetic_builder", FIXTURE)
assert _spec and _spec.loader
builder = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = builder  # dataclasses resolve annotations through sys.modules
_spec.loader.exec_module(builder)

TABLES = (
    "analysis_run, field_score, llm_call_ledger, model_call, experiment_run, experiment_config,"
    " gold_label, gold_line, sample_variant, research_sample, research_dataset,"
    " glossary_term, glossary"
)
FINAL_NAME, PILOT_NAME = "thesis-v1-synthetic-final", "thesis-v1-synthetic-pilot"
CONTRACT_6 = set(THESIS_V1.contract_fields)
BOQ_6 = set(THESIS_V1.boq_fields)
DASH = thesis_report.DASH

# --- scripted failures of the mock (keys: source_doc_ref, condition, repetition) ----------
INVALID_JSON = {
    ("THS-F-C02", "RU_STANDARD", 1): "not json {",
    ("THS-F-B05", "KZ_STANDARD", 0): '```json\n{"lines": []}\n```',
    ("THS-P-C00", "KZ_VARIANT", 0): "{broken",
}
SCHEMA_ERROR = {("THS-F-B09", "MIXED_VARIANT", 1): '{"lines": {}}'}
INFRA_ALWAYS = {
    ("THS-F-C04", "MIXED_STANDARD", 2),
    ("THS-F-B07", "RU_VARIANT", 0),
    ("THS-P-B01", "RU_STANDARD", 1),
}
INFRA_TRANSIENT = {("THS-F-C01", "KZ_STANDARD", 0), ("THS-F-B03", "MIXED_STANDARD", 2)}


def contract_answer(doc: Any, cond: str, rep: int) -> dict[str, Any]:
    """Correct record for STANDARD; planted VARIANT errors (all six thesis error codes)."""
    kk = cond.startswith(("KZ", "MIXED"))
    ans: dict[str, Any] = {
        "contract_number": doc.number,
        "contract_date": doc.date_iso,
        "customer": doc.customer_kk if kk else doc.customer_ru,
        "contractor": doc.contractor_kk if kk else doc.contractor_ru,
        "total_amount": builder.plain(doc.amount),
        "currency": "KZT",  # requested by the schema, never scored under thesis_v1
        "completion_deadline": doc.deadline_ru,
    }
    i = doc.index
    if cond == "RU_VARIANT":
        if i % 3 == 0:
            ans["contractor"] = ans["customer"]  # wrong field
        elif i % 3 == 1:
            ans["contractor"] = None  # missing (all 3 runs: consistent None)
    elif cond == "KZ_VARIANT":
        if i % 2 == 0:
            ans["total_amount"] = "30"  # grounded (advance %) but wrong: wrong value
        else:
            ans["contract_number"] = "XYZ-999"  # not in the text: unsupported value
    elif cond == "MIXED_VARIANT" and i == 0 and rep == 2:
        ans["completion_deadline"] = "45 календарных дней"  # one run differs
    return ans


def boq_answer(doc: Any, cond: str) -> dict[str, Any]:
    cells = doc.row_cells[cond]
    line: dict[str, Any] = {
        "item_code": cells[1],
        "description": cells[2],
        "unit": cells[3],
        "quantity": f"{doc.qty:.1f}",
        "unit_price": builder.plain(doc.price),
        "line_total": builder.plain(doc.qty * doc.price),
    }
    i = doc.index
    if cond == "RU_VARIANT" and i % 2 == 0:
        line["unit"] = None  # missing
    elif cond == "KZ_VARIANT":
        line["description"] = doc.row_cells["KZ_STANDARD"][2]  # standard term: unsupported
    elif cond == "MIXED_VARIANT" and i % 3 == 0:
        line["quantity"] = line["unit_price"]  # wrong field
    lines = [line]
    if cond == "KZ_STANDARD" and i % 5 == 0:
        lines.append({**line, "item_code": "2", "description": "Итого"})  # spurious row
    return {"lines": lines}


class ThesisMock:
    """Provider FACTORY around ``inference.mock.MockLlm`` (offline, zero cost).

    The excerpt and condition are recovered from the rendered document text, the repetition
    from the per-call seed (``model_seed + r``): every answer is a pure function of
    (excerpt, condition, repetition, attempt), so the run is deterministic."""

    def __init__(self, truths: dict[str, Any]) -> None:
        self.by_text = {t: (ref, c) for ref, d in truths.items() for c, t in d.texts.items()}
        assert len(self.by_text) == 6 * len(truths), "condition texts must be unique"
        self.truths = truths
        self.model_seed = 0
        self.attempts: Counter[tuple[str, str, int]] = Counter()
        self.mocks: list[MockLlm] = []

    def bind(self, config: ExperimentConfig) -> ThesisMock:
        self.model_seed = config.model_seed
        return self

    def __call__(self, cfg: ModelConfig) -> _Bound:
        return _Bound(self, cfg)

    def respond(self, cfg: ModelConfig, request: StructuredRequest) -> LlmResponse:
        m = re.search(r"<<<DOCUMENT\n(.*)\nDOCUMENT>>>", request.user, flags=re.DOTALL)
        assert m, request.user[:200]
        ref, cond = self.by_text[m.group(1)]
        assert cfg.seed is not None
        rep = cfg.seed - self.model_seed
        assert rep in (0, 1, 2), rep
        key = (ref, cond, rep)
        self.attempts[key] += 1
        doc = self.truths[ref]
        item: Any
        if key in INFRA_ALWAYS or (key in INFRA_TRANSIENT and self.attempts[key] == 1):
            item = timeout_error()
        elif key in INVALID_JSON:
            item = INVALID_JSON[key]
        elif key in SCHEMA_ERROR:
            item = SCHEMA_ERROR[key]
        elif doc.doc_type == "contract":
            item = contract_answer(doc, cond, rep)
        else:
            item = boq_answer(doc, cond)
        mock = MockLlm(cfg, queue=[item])
        self.mocks.append(mock)
        return mock.complete_structured(request)


class _Bound:
    def __init__(self, owner: ThesisMock, cfg: ModelConfig) -> None:
        self._owner, self._cfg = owner, cfg

    @property
    def config(self) -> ModelConfig:
        return self._cfg

    @property
    def is_hosted(self) -> bool:
        return False

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        return self._owner.respond(self._cfg, request)


# --- helpers ---------------------------------------------------------------------------------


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
    cap = capsys.readouterr()
    assert code == 0, (argv, cap.out, cap.err)
    return json.loads(cap.out) if cap.out.strip() else None


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def r1(x: float) -> str:
    """Independent one-decimal ROUND_HALF_UP formatting (the documented report rule)."""
    d = Decimal(repr(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{abs(d) if d == 0 else d:.1f}"


def ci_str(lo: str, hi: str) -> str:
    return f"[{r1(float(lo))}; {r1(float(hi))}]"


LANG = {"RU": "Russian", "KZ": "Kazakh", "MIX": "Mixed"}
SID = {"RU": "S1", "KZ": "S2", "MIX": "S3"}
DT = {"contract": "Contracts", "boq": "Bills of quantities"}


def _doc_matrix(fs: list[dict[str, str]], variant: str) -> dict[tuple[str, str, str], float]:
    """A_{d,k} recomputed from field_scores.csv (one unit per field: thesis_v1)."""
    per_call: dict[tuple[str, str, str, str], list[int]] = defaultdict(list)
    infra: set[tuple[str, str, str, str]] = set()
    for r in fs:
        key = (r["doc_type"], r["sample_id"], r["condition"], r["repetition"])
        per_call[key].append(r["is_correct"] == "true")
        if r["error_category"] == "infra_failure":
            infra.add(key)
    by_cell: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    for key, units in per_call.items():
        if variant == "EXCL_INFRA" and key in infra:
            continue
        by_cell[key[:3]].append(sum(units) / len(units))
    return {k: fmean(v) for k, v in by_cell.items()}


# --- the test ------------------------------------------------------------------------------


def test_thesis_v1_end_to_end_synthetic(
    sf: sessionmaker[Session], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # 1. SYNTHETIC datasets ------------------------------------------------------------------
    final_dir, pilot_dir = tmp_path / "final", tmp_path / "pilot"
    truths = builder.write_dataset(
        final_dir, name=FINAL_NAME, kind="final", n_contract=15, n_boq=15,
        prefix="THS-F", num_offset=0, disagree=True,
    )  # fmt: skip
    truths |= builder.write_dataset(
        pilot_dir, name=PILOT_NAME, kind="pilot", n_contract=2, n_boq=3,
        prefix="THS-P", num_offset=15, disagree=False,
    )  # fmt: skip
    assert all(builder.SYNTHETIC_MARKER in t for d in truths.values() for t in d.texts.values())

    # 2. import -> validate (thesis_v1: zero issues, zero warnings) -> freeze datasets
    final = cli(capsys, sf, "import-dataset", str(final_dir))
    pilot = cli(capsys, sf, "import-dataset", str(pilot_dir))
    assert (final["kind"], pilot["kind"]) == ("final", "pilot")
    for name, counts in ((FINAL_NAME, {"contract": 15, "boq": 15}), (PILOT_NAME, None)):
        rep = cli(capsys, sf, "validate", name, "--profile", "thesis_v1", "--freeze")
        assert rep["ok"] and rep["issues"] == [] and rep["warnings"] == [], rep["issues"][:5]
        assert rep["protocol_profile"] == {"id": "thesis_v1", "sha256": THESIS_V1.sha256}
        if counts:
            assert rep["counts"] == counts
            # planted A/B disagreements (adjudicated) keep agreement >= 0.90
            assert rep["agreement"]["customer"]["agreed"] == 14
            assert rep["agreement"]["quantity"]["agreed"] == 14
            assert "currency" not in rep["agreement"]
    with sf() as s:
        datasets = {d.name: d for d in s.scalars(select(ResearchDataset))}
        assert all(d.frozen_at is not None and d.glossary_id for d in datasets.values())
        final_ds = datasets[FINAL_NAME]
        n_docs = len({r.sample_ref for r in load_variant_refs(s, final_ds.id)})
        assert n_docs == 30

    # 3. freeze config (thesis_v1, T=0, 3 runs, B=2000) bound to the final dataset
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "name": "thesis-v1-e2e-synthetic-mock",
                "provider": "mock",
                "model_id": "mock-1",
                "protocol_profile": "thesis_v1",
                "dataset": FINAL_NAME,
                "repetitions": 3,
                "bootstrap_resamples": 2000,
                "params": {
                    "temperature": 0.0,
                    "top_p": 1.0,
                    "max_output_tokens": 1024,
                    "retry": {"max_attempts": 3, "backoff_base_s": 0.0},
                },
            }
        ),
        encoding="utf-8",
    )
    frozen = cli(capsys, sf, "freeze", str(cfg_file))
    config_id = frozen["config_id"]
    assert frozen["protocol_profile"] == {"id": "thesis_v1", "sha256": THESIS_V1.sha256}
    with sf() as s:
        cfg = s.get(ExperimentConfig, config_id)
        assert cfg is not None and cfg.status == "frozen" and cfg.freeze_sha256
        m = cfg.freeze_manifest or {}
        assert m["protocol"]["id"] == "thesis_v1" and m["protocol"]["sha256"] == THESIS_V1.sha256
        assert m["glossary_id"] == str(final_ds.glossary_id) == str(cfg.glossary_id)
        assert m["glossary_sha256"] and m["glossary_full_sha256"]
        assert m["code"]["sha256"] == code_block()["sha256"] and m["code"]["files"]
        assert (m["repetitions"], m["bootstrap_resamples"]) == (3, 2000)
        assert m["params"]["temperature"] == 0.0
        assert m["dataset"]["planned_calls"] == 540
        assert verify_frozen(s, cfg) == []
        model_seed, boot_seed = cfg.model_seed, cfg.bootstrap_seed

    # 4. dry runs write nothing and plan 90 / 540 calls under the profile
    for kind, ds, n in (("pilot", PILOT_NAME, 90), ("final", FINAL_NAME, 540)):
        dry = cli(
            capsys, sf, "run", config_id, "--kind", kind, "--provider", "mock",
            "--dataset", ds, "--dry-run",
        )  # fmt: skip
        assert dry["planned_calls"] == n and dry["protocol_problems"] == []
        assert dry["protocol_profile"] == "thesis_v1"
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(ModelCall)) == 0

    mock = ThesisMock(truths)

    def run(kind: str, ds: str) -> dict[str, Any]:
        out: dict[str, Any] = cli(
            capsys, sf, "run", config_id, "--kind", kind, "--provider", "mock", "--dataset", ds,
            provider_override=mock.bind,
        )  # fmt: skip
        return out

    # 5. pilot (90 calls) -> score -> labelled pilot analysis
    p = run("pilot", PILOT_NAME)
    assert (p["status"], p["executed"], p["remaining"]) == ("completed", 90, 0)
    assert cli(capsys, sf, "score", p["run_id"])["units_written"] == 2 * 3 * 6 * 6 + 3 * 18 * 6
    pa = cli(capsys, sf, "analyze", p["run_id"], "--pilot", "--out-dir", str(tmp_path / "pa"))
    assert pa["is_pilot"] and pa["protocol_profile"] == "thesis_v1" and not pa["warnings"]
    pc = read_csv(tmp_path / "pa" / "contrasts_thesis_v1.csv")
    assert {r["decision_thesis"] for r in pc if r["family"] == "primary"} == {
        "pilot_not_confirmatory"
    }
    with sf() as s:
        pilot_run = s.get(ExperimentRun, p["run_id"])
        assert pilot_run is not None and pilot_run.planned_calls == 90
        assert pilot_run.infra_failed_calls == 1 and pilot_run.model_failed_calls == 1

    # 6. final run: 540 planned calls, unique ids, saved randomized order
    f = run("final", FINAL_NAME)
    run_id = f["run_id"]
    assert (f["status"], f["executed"], f["remaining"]) == ("completed", 540, 0)
    status = cli(capsys, sf, "status", run_id)
    assert status["planned_calls"] == 540 and status["by_status"]["terminal"] == 540
    assert status["by_outcome"] == {
        "ok": 535, "invalid_json": 2, "schema_error": 1, "infra_failure": 2,
    }  # fmt: skip
    with sf() as s:
        calls = list(
            s.scalars(
                select(ModelCall)
                .where(ModelCall.experiment_run_id == run_id)
                .order_by(ModelCall.order_position)
            )
        )
        assert len(calls) == 540 and len({c.id for c in calls}) == 540
        assert [c.order_position for c in calls] == list(range(540))
        assert len({(c.sample_variant_id, c.repetition_index) for c in calls}) == 540
        cfg = s.get(ExperimentConfig, config_id)
        assert cfg is not None
        plan = build_call_plan(load_variant_refs(s, final_ds.id), 3, cfg.call_order_seed)
        stored = [(c.sample_variant_id, c.repetition_index) for c in calls]
        assert stored == [(pc_.variant.variant_id, pc_.repetition_index) for pc_ in plan]
        assert plan_sha256(plan) == (cfg.freeze_manifest or {})["dataset"]["call_plan_sha256"]
        canonical = sorted(plan, key=lambda x: (x.variant.sample_ref, x.variant.condition))
        assert [x.key for x in plan] != [x.key for x in canonical]  # really permuted
        assert {c.model_seed_used - model_seed for c in calls} == {0, 1, 2}
        attempts = {
            (s.get(SampleVariant, c.sample_variant_id).condition, c.attempts)  # type: ignore[union-attr]
            for c in calls
            if c.attempts != 1
        }
        assert attempts == {("MIXED_STANDARD", 3), ("RU_VARIANT", 3), ("KZ_STANDARD", 2),
                            ("MIXED_STANDARD", 2)}  # fmt: skip
        # ledger: one row per attempt; mock records no output-mode metadata
        ledger = list(
            s.scalars(select(LlmCallLedger).where(LlmCallLedger.experiment_run_id == run_id))
        )
        assert len(ledger) == 546
        assert Counter(r.outcome for r in ledger) == {
            "ok": 535, "model_failure": 3, "infra_failure": 8,
        }  # fmt: skip
        assert all(r.config.get("output_mode") is None for r in ledger)
        assert all(r.provider == "mock" and r.model_id == "mock-1" for r in ledger)
        assert all(r.config["temperature"] == 0.0 for r in ledger)
        assert {r.config["seed"] - model_seed for r in ledger} == {0, 1, 2}
        assert all(not r.is_hosted and (r.cost_usd or 0) == 0 for r in ledger)
        # raw outputs kept verbatim, incl. the exploratory (unscored) currency
        assert any('"currency": "KZT"' in (c.raw_text or "") for c in calls)
    assert all(m.calls for m in mock.mocks)  # every answer came from MockLlm

    # 7. score: 540 calls x 6 fields (contract 6, BoQ 1 line x 6) = 3,240 field predictions
    scored = cli(capsys, sf, "score", run_id)
    assert scored == {"calls": 540, "units_written": 3240, "units_existing": 0}
    assert cli(capsys, sf, "score", run_id)["units_written"] == 0  # idempotent

    # 8. analyze twice + export: byte-identical
    a1, a2, ex = tmp_path / "a1", tmp_path / "a2", tmp_path / "ex"
    o1 = cli(capsys, sf, "analyze", run_id, "--out-dir", str(a1))
    o2 = cli(capsys, sf, "analyze", run_id, "--out-dir", str(a2))
    assert o2["row_counts"] == o1["row_counts"]
    cli(capsys, sf, "export", run_id, "--out-dir", str(ex))
    assert not o1["is_pilot"] and o1["protocol_profile"] == "thesis_v1" and not o1["warnings"]
    assert o1["protocol_exports"] == ["error_categories_labelled.csv", "contrasts_thesis_v1.csv"]
    names = sorted(p_.name for p_ in a1.iterdir())
    assert names == sorted(p_.name for p_ in a2.iterdir()) == sorted(p_.name for p_ in ex.iterdir())
    for name in names:
        assert (a1 / name).read_bytes() == (a2 / name).read_bytes() == (ex / name).read_bytes(), (
            name
        )
    with sf() as s:
        runs = s.scalars(select(AnalysisRun).where(AnalysisRun.experiment_run_id == run_id)).all()
        assert len(runs) == 4 and {r.bootstrap_resamples for r in runs} == {2000}
        assert {r.bootstrap_seed for r in runs} == {boot_seed}
        cfg = s.get(ExperimentConfig, config_id)
        assert cfg is not None and verify_frozen(s, cfg) == []  # still intact after the run

    manifest = json.loads((a1 / "manifest.json").read_text("utf-8"))
    assert manifest["analysis_kind"] == "final" and manifest["label"] == "FINAL"
    assert manifest["freeze_manifest"]["protocol"]["id"] == "thesis_v1"
    assert manifest["row_counts"]["calls.csv"] == 540
    assert manifest["row_counts"]["field_scores.csv"] == 3240
    for name, cols in COLUMNS.items():
        header = (a1 / name).read_text("utf-8").splitlines()[0].split(",")
        want = ["p_holm_exploratory" if c == "p_holm" else c for c in cols]
        assert header == want, name

    # 9. scores: only the six thesis fields per doc type; thesis error labels
    fs = read_csv(a1 / "field_scores.csv")
    assert len(fs) == 3240
    fields = defaultdict(set)
    for r in fs:
        fields[r["doc_type"]].add(r["field_name"])
    assert fields == {"contract": CONTRACT_6, "boq": BOQ_6}
    assert {r["line_key"] for r in fs if r["doc_type"] == "boq"} == {"L01"}
    cats = Counter((r["doc_type"], r["error_category"]) for r in fs)
    for dt in ("contract", "boq"):  # every thesis error code occurs in this synthetic run
        assert {c for d, c in cats if d == dt} <= set(THESIS_ERROR_LABELS)
    assert {c for _, c in cats} == set(THESIS_ERROR_LABELS)
    assert cats[("contract", "invalid_json")] == 6 and cats[("boq", "invalid_json")] == 12
    assert cats[("contract", "infra_failure")] == 6 and cats[("boq", "infra_failure")] == 6
    labelled = read_csv(a1 / "error_categories_labelled.csv")
    assert labelled and all(
        r["error_label"] == THESIS_ERROR_LABELS[r["error_category"]] for r in labelled
    )
    calls_csv = read_csv(a1 / "calls.csv")
    assert len(calls_csv) == 540 and {r["run_kind"] for r in calls_csv} == {"final"}
    # repetitions individually identifiable: 180 calls per run index, each (excerpt,
    # condition) present once per run
    assert Counter(r["repetition"] for r in calls_csv) == {"0": 180, "1": 180, "2": 180}
    assert len({(r["sample_id"], r["condition"], r["repetition"]) for r in calls_csv}) == 540
    assert len({r["call_id"] for r in calls_csv}) == 540
    spurious = read_csv(a1 / "boq_spurious_lines.csv")
    # one spurious row in KZ_S of B00/B05/B10 x 3 runs, minus B05 run 0 (invalid JSON)
    assert sum(int(r["n_spurious"]) for r in spurious) == 3 * 3 - 1

    # 10. contrasts: S1-S3 x doc type, B=2000, unadjusted-CI decisions
    contrasts = read_csv(a1 / "contrasts.csv")
    con = {(r["analysis_variant"], r["doc_type"], r["contrast_id"], r["field_name"]): r
           for r in contrasts}  # fmt: skip
    for dt in ("contract", "boq"):
        for cid in ("S1", "S2", "S3"):
            r = con[("ALL", dt, cid, "__macro__")]
            assert r["family"] == "primary" and r["B"] == "2000"
            assert r["bootstrap_seed"] == str(boot_seed) and r["n_docs"] == "15"
            assert r["ci_low_pp"] and r["ci_high_pp"]
            assert r["decision"] == unadjusted_ci_decision(
                cid, float(r["estimate_pp"]), float(r["ci_low_pp"]), float(r["ci_high_pp"])
            )
            for variant in ("EXCL_INFRA",) + (
                ("ALL_BOQ5", "EXCL_INFRA_BOQ5") if dt == "boq" else ()
            ):
                sens = con[(variant, dt, cid, "__macro__")]
                assert sens["B"] == "2000" and sens["ci_low_pp"] and sens["ci_high_pp"]
        assert ("ALL_BOQ5", "contract", "S1", "__macro__") not in con
    assert {r["family"] for r in contrasts if r["analysis_variant"] == "ALL_BOQ5"} == {
        "sensitivity"
    }
    # A9: only the ALL analysis is confirmatory; EXCL_INFRA is a sensitivity analysis
    assert {r["family"] for r in contrasts if r["analysis_variant"] != "ALL"} <= {
        "sensitivity", "secondary", "exploratory"
    }  # fmt: skip
    assert all(r["decision"] == "" for r in contrasts if r["analysis_variant"] != "ALL")
    thesis_rows = read_csv(a1 / "contrasts_thesis_v1.csv")
    assert all(
        r["decision_thesis"] == (r["decision"] if r["family"] == "primary" else "")
        for r in thesis_rows
    )
    # hand-derived point estimates of the scripted mock (pp)
    est = {k: float(v["estimate_pp"]) for k, v in con.items() if v["estimate_pp"]}
    assert est[("ALL", "contract", "S1", "__macro__")] == pytest.approx(-400 / 45)
    assert est[("ALL", "contract", "S2", "__macro__")] == pytest.approx(-100 / 6)
    assert est[("ALL", "contract", "S3", "__macro__")] == pytest.approx(100 / 54)
    assert est[("EXCL_INFRA", "contract", "S3", "__macro__")] == pytest.approx(-100 / 270)
    assert est[("ALL", "boq", "S1", "__macro__")] == pytest.approx(-100 / 9)
    assert est[("EXCL_INFRA", "boq", "S1", "__macro__")] == pytest.approx(-400 / 45)
    assert est[("ALL", "boq", "S2", "__macro__")] == pytest.approx(-1300 / 90)
    assert est[("ALL", "boq", "S3", "__macro__")] == pytest.approx(-200 / 27)
    # without description the KZ effect (planted only in description) vanishes
    assert est[("ALL_BOQ5", "boq", "S2", "__macro__")] == pytest.approx(100 / 45)
    decisions = {(dt, cid): con[("ALL", dt, cid, "__macro__")]["decision"]
                 for dt in ("contract", "boq") for cid in ("S1", "S2", "S3")}  # fmt: skip
    assert decisions[("contract", "S2")] == "supported"  # degenerate CI [-16.7; -16.7]
    assert decisions[("contract", "S3")] == "not_supported"  # CI covers 0
    # the thesis decision reads the UNADJUSTED CI: contract S1 is supported (CI excludes 0)
    # although its exploratory Holm p-value is above 0.05
    s1 = con[("ALL", "contract", "S1", "__macro__")]
    assert decisions[("contract", "S1")] == "supported" and float(s1["ci_high_pp"]) < 0
    assert float(s1["p_holm_exploratory"]) > 0.05

    # 11. response consistency: per language + POOLED, with n_consistent_all_none
    rc = read_csv(a1 / "response_consistency.csv")
    pooled = {(r["doc_type"], r["terminology"]): r for r in rc if r["language"] == "POOLED"}
    assert set(pooled) == {(d, t) for d in ("contract", "boq") for t in ("STANDARD", "VARIANT")}
    for r in pooled.values():
        assert int(r["n_positions"]) + int(r["n_incomplete"]) == 270  # 15 x 3 x 6
    assert pooled[("contract", "VARIANT")]["n_consistent_all_none"] == "5"
    assert pooled[("boq", "VARIANT")]["n_consistent_all_none"] == "8"
    assert (pooled[("contract", "STANDARD")]["n_incomplete"], pooled[("contract", "STANDARD")]
            ["n_consistent"]) == ("6", "258")  # fmt: skip
    assert {r["language"] for r in rc} == {"RU", "KZ", "MIXED", "POOLED"}
    assert json.loads((a1 / "response_consistency.json").read_text("utf-8"))["rows"]

    # 12. thesis report (Tables 1-5): no '—', every number derivable from the exports
    rep_dir = tmp_path / "report"
    assert thesis_report.main([str(a1), "--out", str(rep_dir)]) == 0
    md = (rep_dir / "thesis_tables.md").read_text("utf-8")
    html_text = (rep_dir / "thesis_tables.html").read_text("utf-8")
    assert DASH not in md and DASH not in html_text, md
    report = thesis_report.build_report(a1)
    assert report.missing == []
    assert f"Run id: {run_id}" in report.header_lines
    assert "Profile id: thesis_v1" in report.header_lines
    manifest_sha = hashlib.sha256((a1 / "manifest.json").read_bytes()).hexdigest()
    assert f"Manifest sha256: {manifest_sha}" in report.header_lines
    t1, t2, t3, t4, t5 = report.tables
    acc = {(r["analysis_variant"], r["doc_type"], r["condition"], r["field_name"]): r
           for r in read_csv(a1 / "condition_accuracy.csv")}  # fmt: skip

    # Table 1 + independent recomputation of accuracies/effects from field_scores.csv
    for variant in ("ALL", "EXCL_INFRA"):
        mat = _doc_matrix(fs, variant)
        for dt in ("contract", "boq"):
            for lang in ("RU", "KZ", "MIX"):
                for t in ("S", "V"):
                    cells = [v for (d, _, c), v in mat.items() if d == dt and c == f"{lang}_{t}"]
                    got = float(acc[(variant, dt, f"{lang}_{t}", "__macro__")]["accuracy"])
                    assert got == pytest.approx(fmean(cells), abs=1e-9)
                diffs = [
                    mat[(dt, sid, f"{lang}_V")] - mat[(dt, sid, f"{lang}_S")]
                    for (d, sid, c) in mat
                    if d == dt and c == f"{lang}_S" and (dt, sid, f"{lang}_V") in mat
                ]
                want = fmean(diffs) * 100
                assert float(con[(variant, dt, SID[lang], "__macro__")]["estimate_pp"]) == (
                    pytest.approx(want, abs=1e-9)
                )
    expected1 = []
    for dt in ("contract", "boq"):
        for lang in ("RU", "KZ", "MIX"):
            s_, v_ = (
                acc[("ALL", dt, f"{lang}_S", "__macro__")],
                acc[("ALL", dt, f"{lang}_V", "__macro__")],
            )
            c_ = con[("ALL", dt, SID[lang], "__macro__")]
            expected1.append([
                DT[dt], LANG[lang], s_["n_docs"], r1(float(s_["accuracy"]) * 100),
                r1(float(v_["accuracy"]) * 100), r1(float(c_["estimate_pp"])),
                ci_str(c_["ci_low_pp"], c_["ci_high_pp"]),
            ])  # fmt: skip
    assert t1.rows == expected1

    # Table 2: mean of the three per-language field accuracies; C1 per field
    expected2 = []
    for dt, flist in (
        ("contract", thesis_report.CONTRACT_FIELDS),
        ("boq", thesis_report.BOQ_FIELDS),
    ):
        for fname, flabel in flist:
            means = []
            for t in ("S", "V"):
                nums = [float(acc[("ALL", dt, f"{lang}_{t}", fname)]["accuracy"])
                        for lang in ("RU", "KZ", "MIX")]  # fmt: skip
                means.append(r1(sum(nums) / len(nums) * 100))
            c_ = con[("ALL", dt, "C1", fname)]
            expected2.append([DT[dt], flabel, *means, r1(float(c_["estimate_pp"])),
                              ci_str(c_["ci_low_pp"], c_["ci_high_pp"])])  # fmt: skip
    assert t2.rows == expected2
    assert {r[1] for r in t2.rows if r[0] == "Contracts"} == {
        lab for _, lab in thesis_report.CONTRACT_FIELDS
    }

    # Table 3: counts recounted from field_scores.csv; denominators 810 (A9 Table 3)
    recount = Counter((r["doc_type"], r["terminology"][:1], r["error_category"]) for r in fs)
    den = Counter((r["doc_type"], r["terminology"][:1]) for r in fs)
    assert set(den.values()) == {810}
    expected3 = []
    for code, label in thesis_report.ERROR_ROWS:
        row = [label]
        for dt in ("contract", "boq"):
            for t in ("S", "V"):
                n = recount[(dt, t, code)]
                row.append(f"{n} ({r1(n / den[(dt, t)] * 100)}%)")
        expected3.append(row)
    assert t3.rows == expected3
    assert all("810 field predictions" in n for n in t3.notes)
    assert [r[0] for r in t3.rows] == [
        "Missing", "Wrong value", "Wrong field", "Unsupported value", "Invalid JSON",
        "Service failure (separate label)",
    ]  # fmt: skip

    # Table 4: sensitivity effects straight from contrasts.csv
    expected4 = []
    for lang in ("RU", "KZ", "MIX"):
        for variant, label in thesis_report.SENS_ROWS:
            row = [LANG[lang], label]
            for dt in ("contract", "boq"):
                if dt == "contract" and variant == "ALL_BOQ5":
                    row += ["not applicable", "not applicable"]
                    continue
                c_ = con[(variant, dt, SID[lang], "__macro__")]
                row += [r1(float(c_["estimate_pp"])), ci_str(c_["ci_low_pp"], c_["ci_high_pp"])]
            expected4.append(row)
    assert t4.rows == expected4

    # Table 5: pooled consistency, recomputed from field_scores.csv
    pos: dict[tuple[str, str, str, str, str], dict[str, dict[str, str]]] = defaultdict(dict)
    for r in fs:
        key = (r["doc_type"], r["terminology"], r["sample_id"], r["condition"], r["field_name"])
        pos[key][r["repetition"]] = r
    share: dict[tuple[str, str], tuple[int, int]] = {}
    empty: dict[tuple[str, str], int] = defaultdict(int)
    for (dt, term, *_), reps in pos.items():
        n_ok, n = share.get((dt, term), (0, 0))
        if any(x["error_category"] == "infra_failure" for x in reps.values()):
            continue
        values = {x["predicted_canonical"] for x in reps.values()}
        same = len(values) == 1
        share[(dt, term)] = (n_ok + int(same), n + 1)
        empty[(dt, term)] += int(values == {""})
    expected5 = [
        [label] + [r1(share[(dt, term)][0] / share[(dt, term)][1] * 100) for dt in DT]
        for term, label in (("STANDARD", "Standard"), ("VARIANT", "Variant"))
    ]
    assert t5.rows == expected5
    for (dt, term), (_, n) in share.items():
        assert pooled[(dt, term)]["n_positions"] == str(n)
        assert pooled[(dt, term)]["n_consistent_all_none"] == str(empty[(dt, term)])
    assert t5.notes == [
        f"Positions ({DT[dt]}, {term.lower()}): {share[(dt, term)][1]}; "
        f"consistent because all three runs were empty: {empty[(dt, term)]}"
        for dt in DT
        for term in ("STANDARD", "VARIANT")
    ]

    # every number printed in the tables is one of the derived values above
    printed = set(re.findall(r"-?\d+(?:\.\d+)?", "\n".join(
        "|".join(r) for t in report.tables for r in t.rows)))  # fmt: skip
    derived = set(re.findall(r"-?\d+(?:\.\d+)?", json.dumps(
        [expected1, expected2, expected3, expected4, expected5], ensure_ascii=False)))  # fmt: skip
    assert printed <= derived
