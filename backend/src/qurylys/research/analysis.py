"""Analysis stage: field_score -> ANALYSIS_PLAN statistics -> CSV exports + analysis_run rows.

Inputs come from the database (field_score + call metadata). Everything numeric is computed by
the pure `evaluation` package; this module only loads, checks completeness, persists and
exports. Re-running on identical inputs yields byte-identical CSVs and manifest: nothing reads
the clock (`generated_at` is the run's own finish time) and row order is fixed.
"""

import csv
import json
import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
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
    ResearchDataset,
    ResearchSample,
    SampleVariant,
)
from qurylys.evaluation.aggregate import (
    SENSITIVITY_FAMILY,
    VARIANTS,
    AnalysisResult,
    ContrastRow,
    analyze,
    error_category_table,
)
from qurylys.evaluation.export import COLUMNS, sha256_file, write_all
from qurylys.evaluation.models import (
    CallRow,
    FieldScoreRow,
    SpuriousRow,
    condition_language,
    condition_terminology,
    parse_condition,
)
from qurylys.evaluation.scoring import SCORING_VERSION
from qurylys.research.errors import NotFoundError, RunRefusedError
from qurylys.research.freeze import DEFAULT_ANALYSIS_PLAN, verify_frozen
from qurylys.research.gold import agreement_rows
from qurylys.research.hashing import git_commit, sha256_bytes, sha256_text
from qurylys.research.protocol import (
    DEFAULT_PROFILE_ID,
    ProtocolProfile,
    UnknownProfileError,
    profile_or_fallback,
    scored_fields,
    unadjusted_ci_decision,
)
from qurylys.research.scoring_stage import expected_units, iter_scored_calls

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_EXPORT_ROOT = REPO_ROOT / "var" / "research_exports"


@dataclass(frozen=True)
class AnalysisOutcome:
    out_dir: Path
    manifest: dict[str, Any]
    analysis_run_ids: list[Any]
    warnings: tuple[str, ...] = ()
    is_pilot: bool = False
    profile_id: str = DEFAULT_PROFILE_ID  # protocol profile the analysis actually used


__all__ = [
    "AnalysisOutcome",
    "ConsistencyRow",
    "git_commit",
    "response_consistency",
    "run_analysis",
]

CONSISTENCY_CSV = "response_consistency.csv"
CONSISTENCY_JSON = "response_consistency.json"
CONSISTENCY_NOTE = (
    "DESCRIPTIVE only (no inference). Unit = (excerpt, condition, field[, line_key]) position; "
    "consistent iff ALL THREE (all planned) runs gave the identical normalised prediction "
    "(invalid_json / no value = None). A position with an infra-failed or missing run is "
    "incomplete: excluded from the share, counted in n_incomplete; "
    "share_incomplete_as_inconsistent counts it as inconsistent. n_consistent_all_none counts "
    "the consistent positions where every run gave None (e.g. 3x invalid JSON): consistent "
    "failure, included in n_consistent and reported separately."
)


@dataclass(frozen=True)
class ConsistencyRow:
    doc_type: str
    language: str  # RU / KK / MIXED, or POOLED
    terminology: str
    n_positions: int  # complete positions (the denominator of `share`)
    n_consistent: int
    n_consistent_all_none: int  # part of n_consistent: every run None (consistent failure)
    share: float | None
    n_incomplete: int
    share_incomplete_as_inconsistent: float | None


def _consistency_row(
    doc_type: str,
    language: str,
    terminology: str,
    consistent: int,
    complete: int,
    incomplete: int,
    all_none: int,
) -> ConsistencyRow:
    total = complete + incomplete
    return ConsistencyRow(
        doc_type,
        language,
        terminology,
        complete,
        consistent,
        all_none,
        consistent / complete if complete else None,
        incomplete,
        consistent / total if total else None,
    )


def response_consistency(
    rows: Sequence[FieldScoreRow], repetitions: int
) -> tuple[ConsistencyRow, ...]:
    """Share of positions where every repetition gave the same normalised prediction.

    Uses ``predicted_canonical`` (the scoring normaliser output) as stored per field score.
    Deterministic ordering; pooled rows (language ``POOLED``) follow the per-language rows of
    each doc_type x terminology.
    """
    pos: dict[tuple[str, str, str, str, str, str, str], dict[int, FieldScoreRow]] = defaultdict(
        dict
    )
    for r in rows:
        key = (
            r.doc_type,
            r.language,
            r.terminology,
            r.sample_id,
            r.condition,
            r.field_name,
            r.line_key,
        )
        pos[key][r.repetition] = r
    # (doc_type, language, terminology) -> [consistent, complete, incomplete, all_none]
    cells: dict[tuple[str, str, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for key, reps in pos.items():
        cell = cells[(key[0], key[1], key[2])]
        if len(reps) < repetitions or any(
            x.error_category == "infra_failure" for x in reps.values()
        ):
            cell[2] += 1
            continue
        cell[1] += 1
        values = {x.predicted_canonical for x in reps.values()}
        if len(values) == 1:
            cell[0] += 1
            if values == {None}:
                cell[3] += 1
    out: list[ConsistencyRow] = []
    pooled: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for (doc_type, language, terminology), (c, n, inc, none) in sorted(cells.items()):
        out.append(_consistency_row(doc_type, language, terminology, c, n, inc, none))
        acc = pooled[(doc_type, terminology)]
        acc[0] += c
        acc[1] += n
        acc[2] += inc
        acc[3] += none
    for (doc_type, terminology), (c, n, inc, none) in sorted(pooled.items()):
        out.append(_consistency_row(doc_type, "POOLED", terminology, c, n, inc, none))
    return tuple(out)


def _write_consistency(target: Path, rows: Sequence[ConsistencyRow]) -> None:
    fields = list(ConsistencyRow.__dataclass_fields__)
    with (target / CONSISTENCY_CSV).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(fields)
        for r in rows:
            w.writerow(["" if getattr(r, f) is None else getattr(r, f) for f in fields])
    payload = {"note": CONSISTENCY_NOTE, "rows": [r.__dict__ for r in rows]}
    (target / CONSISTENCY_JSON).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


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


def check_analysable(
    session: Session,
    run: ExperimentRun,
    config: ExperimentConfig,
    *,
    pilot: bool,
    analysis_plan_path: Path,
) -> None:
    """ANALYSIS_PLAN §1: only `kind = final` runs of the frozen config bound to the run's
    dataset, with intact frozen artifacts (code, plan, data, gold), are analysed. A pilot run
    is analysed only on explicit request and is then labelled and never confirmatory."""
    if run.kind == "pilot":
        if not pilot:
            raise RunRefusedError(
                "pilot run: confirmatory analysis needs a final run; pass --pilot for a "
                "labelled, non-confirmatory pilot analysis"
            )
        return
    if pilot:
        raise RunRefusedError("--pilot was given but the run is a final run")
    problems: list[str] = []
    if config.status != "frozen":
        problems.append("config is not frozen")
    bound = (config.freeze_manifest or {}).get("dataset") or {}
    if bound.get("dataset_id") != str(run.dataset_id):
        problems.append("config was not frozen against the run's dataset")
    problems += [
        f"frozen artifact mismatch: {d}"
        for d in verify_frozen(session, config, analysis_plan_path=analysis_plan_path)
    ]
    if problems:
        raise RunRefusedError("final analysis refused", details=problems)


def run_analysis(
    session_factory: sessionmaker[Session],
    run_id: Any,
    *,
    out_dir: Path | None = None,
    persist: bool = True,
    bootstrap_resamples: int | None = None,
    analysis_plan_path: Path = DEFAULT_ANALYSIS_PLAN,
    pilot: bool = False,
) -> AnalysisOutcome:
    """Analyse a completed, fully scored run for ALL and EXCL_INFRA; export; record the run."""
    with session_factory() as s:
        run = s.get(ExperimentRun, run_id)
        if run is None:
            raise NotFoundError("run not found")
        config = s.get(ExperimentConfig, run.config_id)
        assert config is not None
        check_analysable(s, run, config, pilot=pilot, analysis_plan_path=analysis_plan_path)
        fs_rows = load_field_score_rows(s, run_id)
        check_complete(s, run, fs_rows)
        units = expected_units(s, run.dataset_id)
        repetitions = config.repetitions
        calls = load_call_rows(s, run, config)
        spurious = _spurious_rows(s, run_id)
        agreement = agreement_rows(s, run.dataset_id)
        b = bootstrap_resamples or config.bootstrap_resamples
        seed = config.bootstrap_seed
        stamp = run.finished_at or run.created_at
        freeze_manifest = dict(config.freeze_manifest or {})
        dataset_id = run.dataset_id
        dataset_kind = s.scalar(
            select(ResearchDataset.kind).where(ResearchDataset.id == dataset_id)
        )
        try:  # pilot/draft: an unusable profile falls back (warned); final: refused
            profile, fallback = profile_or_fallback(
                config, dataset_kind=dataset_kind, warn=log.warning
            )
        except UnknownProfileError as exc:
            raise RunRefusedError(f"protocol profile: {exc}") from exc

    fields, warnings = _fields_present(fs_rows, profile)
    if fallback is not None:
        warnings = (fallback, *warnings)
    try:
        result = analyze(
            fs_rows,
            seed,
            b,
            fields=fields,
            variants=VARIANTS,
            expected_units=units,
            repetitions=repetitions,
            confirmatory=not pilot,
        )
    except ValueError as exc:  # coverage violation: never analyse silently shrunk denominators
        raise RunRefusedError(f"analysis refused: {exc}") from exc
    unadjusted = profile.primary_decision == "unadjusted_ci"
    if unadjusted:
        result = apply_primary_decision(result, profile)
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
        analysis_kind="pilot" if pilot else "final",
        holm_exploratory=unadjusted,
    )
    files = {
        name: {"sha256": sha256_file(target / name), "rows": _count(manifest, name)}
        for name in COLUMNS
    }
    consistency = response_consistency(fs_rows, repetitions)
    _write_consistency(target, consistency)
    files[CONSISTENCY_CSV] = {
        "sha256": sha256_file(target / CONSISTENCY_CSV),
        "rows": len(consistency),
    }
    files[CONSISTENCY_JSON] = {
        "sha256": sha256_file(target / CONSISTENCY_JSON),
        "rows": len(consistency),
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
                        "is_pilot": pilot,
                        "analysis_kind": "pilot" if pilot else "final",
                    },
                )
                s.add(row)
                s.flush()
                ids.append(row.id)
    return AnalysisOutcome(target, manifest, ids, warnings, pilot, profile.id)


_CONFIRMATORY_DECISIONS = frozenset({"supported", "contradicted", "not_supported"})
PRIMARY_VARIANT = "ALL"  # A9: the confirmatory analysis; every other variant is sensitivity


def apply_primary_decision(result: AnalysisResult, profile: ProtocolProfile) -> AnalysisResult:
    """Under ``unadjusted_ci`` the primary decision is read from the unadjusted 95 % CI; the
    Holm p-value stays in the ``p_holm_exploratory`` column. Pilot / empty decisions are kept."""
    if profile.primary_decision != "unadjusted_ci":
        return result

    def relabel(r: ContrastRow) -> ContrastRow:
        if r.analysis_variant != PRIMARY_VARIANT and r.family == "primary":
            # A9: EXCL_INFRA is a sensitivity analysis; it carries no confirmatory decision.
            return replace(r, family=SENSITIVITY_FAMILY, decision="")
        if r.decision in _CONFIRMATORY_DECISIONS or (r.family == "primary" and not r.decision):
            # an empty primary decision means no estimate: "not_estimable", as in the CLI export
            return replace(
                r,
                decision=unadjusted_ci_decision(
                    r.contrast_id, r.estimate_pp, r.ci_low_pp, r.ci_high_pp
                ),
            )
        return r

    return replace(result, contrasts=tuple(relabel(r) for r in result.contrasts))


def _fields_present(
    rows: list[FieldScoreRow],
    profile: ProtocolProfile | None = None,
) -> tuple[dict[str, tuple[str, ...]], tuple[str, ...]]:
    """Primary fields that have gold units, per doc type. A primary field without any gold unit
    cannot be analysed; it is dropped and reported loudly (never silently zero-filled)."""
    primary = scored_fields(profile)
    seen: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        seen[r.doc_type].add(r.field_name)
    fields: dict[str, tuple[str, ...]] = {}
    warnings: list[str] = []
    for doc_type, present in seen.items():
        fields[doc_type] = tuple(f for f in primary[doc_type] if f in present)
        missing = [f for f in primary[doc_type] if f not in present]
        if missing:
            warnings.append(f"{doc_type}: primary fields without gold units dropped: {missing}")
    return fields, tuple(warnings)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _count(manifest: dict[str, Any], name: str) -> int:
    return int(manifest["row_counts"][name])
