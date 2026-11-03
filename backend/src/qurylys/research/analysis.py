"""Analysis stage: field_score -> ANALYSIS_PLAN statistics -> CSV exports + analysis_run rows.

Inputs come from the database (field_score + call metadata). Everything numeric is computed by
the pure `evaluation` package; this module only loads, checks completeness, persists and
exports. Re-running on identical inputs yields byte-identical CSVs and manifest: nothing reads
the clock (`generated_at` is the run's own finish time) and row order is fixed.
"""

import subprocess
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import (
    AnalysisRun,
    ExperimentConfig,
    ExperimentRun,
    FieldScore,
    LlmCallLedger,
    ModelCall,
    ResearchSample,
    SampleVariant,
)
from qurylys.evaluation.aggregate import VARIANTS, analyze, error_category_table
from qurylys.evaluation.export import COLUMNS, sha256_file, write_all
from qurylys.evaluation.models import (
    PRIMARY_FIELDS,
    CallRow,
    FieldScoreRow,
    SpuriousRow,
    condition_language,
    condition_terminology,
    parse_condition,
)
from qurylys.evaluation.scoring import SCORING_VERSION
from qurylys.research.errors import NotFoundError, RunRefusedError
from qurylys.research.freeze import DEFAULT_ANALYSIS_PLAN
from qurylys.research.gold import agreement_rows
from qurylys.research.hashing import sha256_bytes, sha256_text
from qurylys.research.scoring_stage import iter_scored_calls

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_EXPORT_ROOT = REPO_ROOT / "var" / "research_exports"


@dataclass(frozen=True)
class AnalysisOutcome:
    out_dir: Path
    manifest: dict[str, Any]
    analysis_run_ids: list[Any]
    warnings: tuple[str, ...] = ()


def git_commit() -> str:
    """`git rev-parse HEAD` of the code that produced the export, or 'unknown'."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = done.stdout.strip()
    return sha if done.returncode == 0 and len(sha) >= 7 else "unknown"


def _f(v: Decimal | None) -> float | None:
    return None if v is None else float(v)


def load_call_rows(session: Session, run: ExperimentRun, config: ExperimentConfig) -> list[CallRow]:
    ledger: dict[Any, list[LlmCallLedger]] = defaultdict(list)
    for entry in session.scalars(
        select(LlmCallLedger)
        .where(LlmCallLedger.experiment_run_id == run.id, LlmCallLedger.model_call_id.is_not(None))
        .order_by(LlmCallLedger.attempt_no, LlmCallLedger.created_at)
    ):
        ledger[entry.model_call_id].append(entry)
    rows = session.execute(
        select(ModelCall, SampleVariant, ResearchSample)
        .join(SampleVariant, SampleVariant.id == ModelCall.sample_variant_id)
        .join(ResearchSample, ResearchSample.id == SampleVariant.sample_id)
        .where(ModelCall.experiment_run_id == run.id, ModelCall.status == "terminal")
        .order_by(ModelCall.order_position)
    ).all()
    out: list[CallRow] = []
    for call, variant, sample in rows:
        code = parse_condition(variant.condition)
        entries = ledger.get(call.id, [])
        costs = [e.cost_usd for e in entries if e.cost_usd is not None]
        in_tok = [e.input_tokens for e in entries if e.input_tokens is not None]
        out_tok = [e.output_tokens for e in entries if e.output_tokens is not None]
        latencies = [e.latency_ms for e in entries if e.latency_ms is not None]
        out.append(
            CallRow(
                experiment_id=config.name,
                config_id=str(config.id),
                run_id=str(run.id),
                run_kind=run.kind,
                freeze_sha256=config.freeze_sha256 or "",
                call_id=str(call.id),
                order_position=call.order_position,
                sample_id=sample.source_doc_ref,
                doc_type=sample.doc_type,
                condition=code,
                language=condition_language(code),
                terminology=condition_terminology(code),
                repetition=call.repetition_index,
                attempts=call.attempts,
                outcome=call.outcome or "",
                failure_kind=call.failure_kind,
                finish_reason=call.finish_reason,
                input_tokens=sum(in_tok) if in_tok else None,
                output_tokens=sum(out_tok) if out_tok else None,
                cost_usd=_f(sum(costs, Decimal(0))) if costs else None,
                latency_ms=latencies[-1] if latencies else None,
                rendered_prompt_sha256=call.rendered_prompt_sha256,
                raw_text_sha256=sha256_text(call.raw_text) if call.raw_text is not None else None,
            )
        )
    return out


def load_field_score_rows(
    session: Session, run_id: Any, scoring_version: str = SCORING_VERSION
) -> list[FieldScoreRow]:
    rows = session.execute(
        select(FieldScore, ModelCall, SampleVariant, ResearchSample)
        .join(ModelCall, ModelCall.id == FieldScore.model_call_id)
        .join(SampleVariant, SampleVariant.id == ModelCall.sample_variant_id)
        .join(ResearchSample, ResearchSample.id == SampleVariant.sample_id)
        .where(ModelCall.experiment_run_id == run_id, FieldScore.scoring_version == scoring_version)
        .order_by(ModelCall.order_position, FieldScore.line_key, FieldScore.field_name)
    ).all()
    out: list[FieldScoreRow] = []
    for fs, call, variant, sample in rows:
        code = parse_condition(variant.condition)
        out.append(
            FieldScoreRow(
                call_id=str(call.id),
                sample_id=sample.source_doc_ref,
                doc_type=sample.doc_type,
                condition=code,
                language=condition_language(code),
                terminology=condition_terminology(code),
                repetition=call.repetition_index,
                field_name=fs.field_name,
                line_key=fs.line_key,
                match_method=fs.match_method or "",
                gold_canonical=fs.expected_normalized or "",
                gold_not_present=fs.expected_normalized is None,
                predicted_raw=fs.predicted_raw or "",
                predicted_canonical=fs.predicted_normalized,
                grounded=fs.grounded,
                is_correct=fs.is_correct,
                error_category=fs.error_category,
                scoring_version=fs.scoring_version,
            )
        )
    return out


def check_complete(session: Session, run: ExperimentRun, rows: list[FieldScoreRow]) -> None:
    """Refuse to analyse an incomplete run or a partially scored one (no silent denominators)."""
    if run.status != "completed":
        raise RunRefusedError(f"run is {run.status}; analysis needs a completed run")
    terminal = session.scalar(
        select(func.count())
        .select_from(ModelCall)
        .where(ModelCall.experiment_run_id == run.id, ModelCall.status == "terminal")
    )
    if terminal != run.planned_calls:
        raise RunRefusedError(f"{terminal} terminal calls but {run.planned_calls} planned")
    scored = len({r.call_id for r in rows})
    if scored != terminal:
        raise RunRefusedError(
            f"only {scored} of {terminal} calls are scored (scoring_version {SCORING_VERSION}); "
            "run `score` first"
        )


def _spurious_rows(session: Session, run_id: Any) -> list[SpuriousRow]:
    out = []
    for rec in iter_scored_calls(session, run_id):
        if rec.doc_type != "boq":
            continue
        out.append(
            SpuriousRow(
                str(rec.call_id),
                rec.sample_ref,
                parse_condition(rec.condition),
                rec.repetition,
                rec.score.n_pred_lines,
                rec.score.n_matched,
                rec.score.n_spurious,
            )
        )
    return out


def run_analysis(
    session_factory: sessionmaker[Session],
    run_id: Any,
    *,
    out_dir: Path | None = None,
    persist: bool = True,
    bootstrap_resamples: int | None = None,
    analysis_plan_path: Path = DEFAULT_ANALYSIS_PLAN,
) -> AnalysisOutcome:
    """Analyse a completed, fully scored run for ALL and EXCL_INFRA; export; record the run."""
    with session_factory() as s:
        run = s.get(ExperimentRun, run_id)
        if run is None:
            raise NotFoundError("run not found")
        config = s.get(ExperimentConfig, run.config_id)
        assert config is not None
        fs_rows = load_field_score_rows(s, run_id)
        check_complete(s, run, fs_rows)
        calls = load_call_rows(s, run, config)
        spurious = _spurious_rows(s, run_id)
        agreement = agreement_rows(s, run.dataset_id)
        b = bootstrap_resamples or config.bootstrap_resamples
        seed = config.bootstrap_seed
        stamp = run.finished_at or run.created_at
        freeze_manifest = dict(config.freeze_manifest or {})
        dataset_id = run.dataset_id

    fields, warnings = _fields_present(fs_rows)
    result = analyze(fs_rows, seed, b, fields=fields, variants=VARIANTS)
    target = out_dir or DEFAULT_EXPORT_ROOT / str(run_id)
    manifest = write_all(
        target,
        calls=calls,
        field_scores=fs_rows,
        analysis=result,
        error_categories=error_category_table(fs_rows),
        spurious=spurious,
        agreement=agreement,
        freeze_manifest=freeze_manifest,
        analysis_code_commit=git_commit(),
        analysis_plan_path=analysis_plan_path,
        generated_at=_iso(stamp),
    )
    files = {
        name: {"sha256": sha256_file(target / name), "rows": _count(manifest, name)}
        for name in COLUMNS
    }
    ids: list[Any] = []
    if persist:
        plan_sha = sha256_bytes(analysis_plan_path.read_bytes())
        with session_factory.begin() as s:
            for variant in VARIANTS:
                row = AnalysisRun(
                    experiment_run_id=run_id,
                    analysis_plan_sha256=plan_sha,
                    scoring_version=SCORING_VERSION,
                    bootstrap_seed=seed,
                    bootstrap_resamples=b,
                    code_commit=manifest["analysis_code_commit"],
                    variant=variant,
                    export_manifest={
                        "files": files,
                        "dataset_id": str(dataset_id),
                        "out_dir": str(target),
                        "fields_analysed": {k: list(v) for k, v in fields.items()},
                        "warnings": list(warnings),
                    },
                )
                s.add(row)
                s.flush()
                ids.append(row.id)
    return AnalysisOutcome(target, manifest, ids, warnings)


def _fields_present(
    rows: list[FieldScoreRow],
) -> tuple[dict[str, tuple[str, ...]], tuple[str, ...]]:
    """Primary fields that have gold units, per doc type. A primary field without any gold unit
    cannot be analysed; it is dropped and reported loudly (never silently zero-filled)."""
    seen: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        seen[r.doc_type].add(r.field_name)
    fields: dict[str, tuple[str, ...]] = {}
    warnings: list[str] = []
    for doc_type, present in seen.items():
        fields[doc_type] = tuple(f for f in PRIMARY_FIELDS[doc_type] if f in present)
        missing = [f for f in PRIMARY_FIELDS[doc_type] if f not in present]
        if missing:
            warnings.append(f"{doc_type}: primary fields without gold units dropped: {missing}")
    return fields, tuple(warnings)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _count(manifest: dict[str, Any], name: str) -> int:
    return int(manifest["row_counts"][name])
