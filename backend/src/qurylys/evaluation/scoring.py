"""Scoring of one parsed prediction against gold for one excerpt (RESEARCH_DESIGN §10).

Deterministic from the stored raw output. Error categories are assigned in the frozen
precedence order of §10 (first match wins). Note: §10 lists ``infra_failure`` (1) before
``invalid_json`` (2); that order is used here.

Units: contract = (call, field); BoQ = (call, field, gold line) with lines matched per §9.
Denominators are always all planned (non-excluded) gold units, so invalid/infra calls
score 0 on every unit (§10, ANALYSIS_PLAN §2).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from qurylys.evaluation import boq_matching
from qurylys.evaluation.boq_matching import match_lines
from qurylys.evaluation.grounding import GROUNDING_VERSION, GroundingIndex
from qurylys.evaluation.models import (
    BOQ_ALL_FIELDS,
    CONTRACT_FIELDS,
    BoqGold,
    CallInput,
    ContractGold,
    GoldValue,
)
from qurylys.evaluation.normalize import normalization_sha256, normalize, raw_to_text

SCORING_VERSION = "1.0.0"


class ErrorCategory(StrEnum):
    INFRA_FAILURE = "infra_failure"
    INVALID_JSON = "invalid_json"
    NONE = "none"
    MISSING = "missing"
    WRONG_FIELD = "wrong_field"
    HALLUCINATED = "hallucinated"
    INCORRECT = "incorrect"


# §10 table, rows 1..7, first match wins.
ERROR_PRECEDENCE: tuple[ErrorCategory, ...] = (
    ErrorCategory.INFRA_FAILURE,
    ErrorCategory.INVALID_JSON,
    ErrorCategory.NONE,
    ErrorCategory.MISSING,
    ErrorCategory.WRONG_FIELD,
    ErrorCategory.HALLUCINATED,
    ErrorCategory.INCORRECT,
)

NA = "n/a"  # match_method for contract units


def scoring_sha256() -> str:
    """Hash of the scoring rule definition (versions, precedence, normaliser hash)."""
    blob = json.dumps(
        {
            "scoring_version": SCORING_VERSION,
            "error_precedence": [c.value for c in ERROR_PRECEDENCE],
            "normalization_sha256": normalization_sha256(),
            "matching_version": boq_matching.MATCHING_VERSION,
            "grounding_version": GROUNDING_VERSION,
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass(frozen=True)
class UnitScore:
    field_name: str
    line_key: str
    match_method: str
    gold_canonical: str
    gold_not_present: bool
    predicted_raw: str
    predicted_canonical: str | None
    grounded: bool | None
    is_correct: bool
    error_category: ErrorCategory


@dataclass(frozen=True)
class CallScore:
    units: tuple[UnitScore, ...]
    n_pred_lines: int = 0
    n_matched: int = 0
    n_spurious: int = 0


def parse_output(doc_type: str, raw_text: str) -> CallInput:
    """Parse a raw model output; schema violations -> ``invalid_json`` (§10 row 2).

    Chosen schema (spec does not fix key names): contract = JSON object; BoQ = JSON object
    with a ``lines`` array of objects. Missing keys inside are fine (-> null).
    """
    try:
        data = json.loads(raw_text)
    except (ValueError, TypeError):
        return CallInput(failure="invalid_json")
    if not isinstance(data, dict):
        return CallInput(failure="invalid_json")
    if doc_type == "contract":
        return CallInput(contract=data)
    lines = data.get("lines")
    if not isinstance(lines, list) or not all(isinstance(x, dict) for x in lines):
        return CallInput(failure="invalid_json")
    return CallInput(boq_lines=tuple(lines))


def _categorize(
    field: str,
    gold: GoldValue,
    raw: object,
    others: list[tuple[str, GoldValue]],
    grounding: GroundingIndex,
) -> tuple[str | None, bool | None, ErrorCategory]:
    pred = normalize(field, raw)
    grounded = None if pred is None else grounding.is_grounded(field, pred)
    if gold.not_present:
        if pred is None:
            return pred, grounded, ErrorCategory.NONE
    elif pred is not None and gold.accepts(pred):
        return pred, grounded, ErrorCategory.NONE
    if pred is None:
        return pred, grounded, ErrorCategory.MISSING
    for f2, g2 in others:
        if g2.excluded or g2.not_present:
            continue
        p2 = normalize(f2, raw)
        if p2 is not None and g2.accepts(p2):
            return pred, grounded, ErrorCategory.WRONG_FIELD
    if not grounded:
        return pred, grounded, ErrorCategory.HALLUCINATED
    return pred, grounded, ErrorCategory.INCORRECT


def _failed_unit(field: str, line_key: str, gold: GoldValue, category: ErrorCategory) -> UnitScore:
    return UnitScore(
        field, line_key, NA, gold.canonical or "", gold.not_present, "", None, None, False, category
    )


def _unit(
    field: str,
    line_key: str,
    method: str,
    gold: GoldValue,
    raw: object,
    others: list[tuple[str, GoldValue]],
    grounding: GroundingIndex,
) -> UnitScore:
    pred, grounded, cat = _categorize(field, gold, raw, others, grounding)
    return UnitScore(
        field,
        line_key,
        method,
        gold.canonical or "",
        gold.not_present,
        raw_to_text(raw) or "",
        pred,
        grounded,
        cat is ErrorCategory.NONE,
        cat,
    )


def _ordered(
    values: Mapping[str, GoldValue], order: tuple[str, ...]
) -> list[tuple[str, GoldValue]]:
    return [(f, values[f]) for f in order if f in values and not values[f].excluded]


def score_contract(gold: ContractGold, call: CallInput, input_text: str) -> CallScore:
    units_gold = _ordered(gold.values, CONTRACT_FIELDS)
    if call.failure or call.contract is None:
        cat = ErrorCategory.INFRA_FAILURE if call.failure == "infra" else ErrorCategory.INVALID_JSON
        return CallScore(tuple(_failed_unit(f, "", g, cat) for f, g in units_gold))
    grounding = GroundingIndex(input_text)
    out = []
    for f, g in units_gold:
        others = [(f2, g2) for f2, g2 in units_gold if f2 != f]
        out.append(_unit(f, "", NA, g, call.contract.get(f), others, grounding))
    return CallScore(tuple(out))


def score_boq(gold: BoqGold, call: CallInput, input_text: str) -> CallScore:
    if call.failure or call.boq_lines is None:
        cat = ErrorCategory.INFRA_FAILURE if call.failure == "infra" else ErrorCategory.INVALID_JSON
        return CallScore(
            tuple(
                _failed_unit(f, line.line_key, g, cat)
                for line in gold.lines
                for f, g in _ordered(line.values, BOQ_ALL_FIELDS)
            )
        )
    grounding = GroundingIndex(input_text)
    gold_codes = [
        line.values["item_code"].canonical if "item_code" in line.values else None
        for line in gold.lines
    ]
    result = match_lines(gold_codes, [p.get("item_code") for p in call.boq_lines])
    out: list[UnitScore] = []
    for line, m in zip(gold.lines, result.matches, strict=True):
        units_gold = _ordered(line.values, BOQ_ALL_FIELDS)
        if m.pred_index is None:  # §9 step 4: every field of an unmatched gold line is missing
            for f, g in units_gold:
                out.append(
                    UnitScore(
                        f,
                        line.line_key,
                        m.method,
                        g.canonical or "",
                        g.not_present,
                        "",
                        None,
                        None,
                        False,
                        ErrorCategory.MISSING,
                    )
                )
            continue
        pred_line = call.boq_lines[m.pred_index]
        for f, g in units_gold:
            others = [(f2, g2) for f2, g2 in units_gold if f2 != f]
            out.append(_unit(f, line.line_key, m.method, g, pred_line.get(f), others, grounding))
    return CallScore(tuple(out), result.n_pred, result.n_matched, result.n_spurious)


def score_call(
    doc_type: str, gold: ContractGold | BoqGold, call: CallInput, input_text: str = ""
) -> CallScore:
    if doc_type == "contract":
        assert isinstance(gold, ContractGold)
        return score_contract(gold, call, input_text)
    assert isinstance(gold, BoqGold)
    return score_boq(gold, call, input_text)
