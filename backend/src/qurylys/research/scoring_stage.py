"""Score every terminal model_call of a completed run against gold and persist field_score.

Pure scoring lives in `evaluation.scoring`; this module only loads gold/calls, maps outcomes to
`CallInput` and writes rows. Writes are idempotent (ON CONFLICT DO NOTHING on the unique key
call/field/line_key/scoring_version), so re-running never duplicates or rewrites a score.
Invalid-JSON, schema-error and infra-failure calls get one row per gold unit (score 0), so
denominators are always the complete planned gold units (RESEARCH_DESIGN 10).
"""

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import (
    ExperimentConfig,
    ExperimentRun,
    FieldScore,
    ModelCall,
    ResearchSample,
    SampleVariant,
)
from qurylys.evaluation.models import (
    BOQ_ALL_FIELDS,
    CONTRACT_FIELDS,
    PRIMARY_FIELDS,
    BoqGold,
    CallInput,
    ContractGold,
    GoldLine,
    GoldValue,
)
from qurylys.evaluation.scoring import (
    SCORING_VERSION,
    CallScore,
    parse_output,
    score_call,
    scoring_sha256,
)
from qurylys.research.errors import NotFoundError, RunRefusedError
from qurylys.research.gold import SampleGold, UnresolvedGoldError, load_gold


@dataclass(frozen=True)
class CallRecord:
    call_id: Any
    sample_ref: str
    doc_type: str
    condition: str
    repetition: int
    order_position: int
    score: CallScore


@dataclass
class ScoreSummary:
    calls: int = 0
    units_written: int = 0
    units_existing: int = 0


def call_input(
    doc_type: str,
    outcome: str | None,
    raw_text: str | None,
    schema: Mapping[str, Any] | None = None,
) -> CallInput:
    """Terminal call -> scorer input. Model failures (invalid_json, schema_error) are
    `invalid_json` (RD 10 row 2); infra failures are `infra` (row 1). An `ok` output is
    re-validated against the frozen output schema, so rescoring applies the same rule."""
    if outcome == "infra_failure":
        return CallInput(failure="infra")
    if outcome in ("invalid_json", "schema_error") or raw_text is None:
        return CallInput(failure="invalid_json")
    return parse_output(doc_type, raw_text, schema)


def _gold_for_call(sample_gold: SampleGold, variant_id: Any) -> ContractGold | BoqGold:
    resolved = sample_gold.for_variant(variant_id)
    if sample_gold.doc_type == "contract":
        return ContractGold({f: resolved[(f, "")] for f in CONTRACT_FIELDS if (f, "") in resolved})
    lines = []
    for line_key, item_code in sample_gold.lines:
        values: dict[str, GoldValue] = {
            f: resolved[(f, line_key)] for f in BOQ_ALL_FIELDS if (f, line_key) in resolved
        }
        if "item_code" not in values and item_code:
            values["item_code"] = GoldValue(item_code)  # GoldLine.item_code_canonical fallback
        lines.append(GoldLine(line_key, values))
    return BoqGold(tuple(lines))


def expected_units(session: Session, dataset_id: Any) -> dict[tuple[str, str], dict[str, int]]:
    """(doc_type, sample_ref) -> {primary field: number of non-excluded gold units}; the
    coverage the analysis requires from every planned call (ANALYSIS_PLAN §1 G_{d,f}).

    BoQ `description` gold is condition-specific: a line counts when it is not excluded, and it
    must have the same exclusion decision in every condition (checked at freeze; a mismatch
    here is refused rather than silently averaged)."""
    out: dict[tuple[str, str], dict[str, int]] = {}
    for sg in load_gold(session, dataset_id).values():
        gold = _gold_for_call(sg, None)
        counts = dict.fromkeys(PRIMARY_FIELDS[sg.doc_type], 0)
        if isinstance(gold, ContractGold):
            for f, g in gold.values.items():
                if f in counts and not g.excluded:
                    counts[f] += 1
        else:
            for line in gold.lines:
                for f, g in line.values.items():
                    if f in counts and not g.excluded:
                        counts[f] += 1
            flags: dict[str, set[bool]] = defaultdict(set)
            for (vid, fname, lkey), unit in sg.units.items():
                if vid is not None and fname == "description":
                    flags[lkey].add(unit.value.excluded)
            if "description" in counts:
                for lkey, seen in sorted(flags.items()):
                    if len(seen) > 1:
                        raise UnresolvedGoldError(
                            f"{sg.ref}: description/{lkey} is excluded in some conditions only"
                        )
                counts["description"] = sum(1 for seen in flags.values() if seen == {False})
        out[(sg.doc_type, sg.ref)] = counts
    return out


def iter_scored_calls(session: Session, run_id: Any) -> Iterator[CallRecord]:
    """Re-score every terminal call of the run (deterministic, no writes)."""
    run = session.get(ExperimentRun, run_id)
    if run is None:
        raise NotFoundError("run not found")
    config = session.get(ExperimentConfig, run.config_id)
    schemas: Mapping[str, Any] = (config.output_schema if config else None) or {}
    gold = load_gold(session, run.dataset_id)
    rows = session.execute(
        select(ModelCall, SampleVariant, ResearchSample)
        .join(SampleVariant, SampleVariant.id == ModelCall.sample_variant_id)
        .join(ResearchSample, ResearchSample.id == SampleVariant.sample_id)
        .where(ModelCall.experiment_run_id == run_id, ModelCall.status == "terminal")
        .order_by(ModelCall.order_position)
    ).all()
    for call, variant, sample in rows:
        sg = gold[sample.id]
        score = score_call(
            sample.doc_type,
            _gold_for_call(sg, variant.id),
            call_input(sample.doc_type, call.outcome, call.raw_text, schemas.get(sample.doc_type)),
            variant.text,
        )
        yield CallRecord(
            call.id,
            sample.source_doc_ref,
            sample.doc_type,
            variant.condition,
            call.repetition_index,
            call.order_position,
            score,
        )


def score_run(session_factory: sessionmaker[Session], run_id: Any) -> ScoreSummary:
    """Write field_score rows for every terminal call of a completed run. Idempotent."""
    summary = ScoreSummary()
    sha = scoring_sha256()
    with session_factory() as s:
        run = s.get(ExperimentRun, run_id)
        if run is None:
            raise NotFoundError("run not found")
        if run.status != "completed":
            raise RunRefusedError(f"run is {run.status}; only a completed run can be scored")
        records = list(iter_scored_calls(s, run_id))
    for rec in records:
        values = [
            {
                "model_call_id": rec.call_id,
                "field_name": u.field_name,
                "line_key": u.line_key,
                "match_method": u.match_method,
                "predicted_raw": u.predicted_raw,
                "predicted_normalized": u.predicted_canonical,
                "expected_normalized": None if u.gold_not_present else u.gold_canonical,
                "grounded": u.grounded,
                "is_correct": u.is_correct,
                "error_category": u.error_category.value,
                "scoring_version": SCORING_VERSION,
                "scoring_sha256": sha,
            }
            for u in rec.score.units
        ]
        summary.calls += 1
        if not values:
            continue
        with session_factory.begin() as s:
            written = len(
                s.execute(
                    pg_insert(FieldScore)
                    .values(values)
                    .on_conflict_do_nothing(constraint="uq_field_score_call_field_line_version")
                    .returning(FieldScore.id)
                ).all()
            )
        summary.units_written += written
        summary.units_existing += len(values) - written
    return summary
