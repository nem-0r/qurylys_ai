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
from decimal import Decimal
from enum import StrEnum
from typing import Any

from qurylys.evaluation import boq_matching, codehash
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
from qurylys.evaluation.normalize import (
    FIELD_KINDS,
    normalization_sha256,
    normalize,
    party_accepts,
    raw_to_text,
)
from qurylys.evaluation.schema import validate_instance

# 1.1.0: outputs validated against the frozen output schema before scoring (§10 row 2);
#        numbers parsed exactly (parse_float=Decimal); party accepted cores (§8.3);
#        normaliser 1.2.0; hash covers the scoring source files.
# 1.2.0: primary BoQ field set now includes `description` (D18/D32, aligned to A6,
#        2026-11-06); unit-level scoring rules unchanged, stored 1.1.0 scores are not reused.
SCORING_VERSION = "1.2.0"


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


_LINE_VALUE_FIELDS = ("quantity", "unit", "unit_price", "line_total")


def _has_line_values(pred_line: Mapping[str, object]) -> bool:
    """A predicted BoQ line carrying none of quantity/unit/unit_price/line_total is not an item
    row (e.g. a section heading); RESEARCH_DESIGN §9 pass 2 never pairs a gold row with it."""
    return any(
        v is not None and str(v).strip() != ""
        for v in (pred_line.get(f) for f in _LINE_VALUE_FIELDS)
    )


def scoring_sha256() -> str:
    """Hash of the scoring rule definition (versions, precedence, normaliser hash)."""
    blob = json.dumps(
        {
            "scoring_version": SCORING_VERSION,
            "error_precedence": [c.value for c in ERROR_PRECEDENCE],
            "normalization_sha256": normalization_sha256(),
            "matching_version": boq_matching.MATCHING_VERSION,
            "grounding_version": GROUNDING_VERSION,
            "source": codehash.files_sha256(codehash.SCORING_FILES),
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


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite JSON constant {name}")


def loads_exact(raw_text: str) -> Any:
    """``json.loads`` that keeps numeric literals exact (Decimal) and rejects NaN/Infinity.

    A float would silently round (``1160000.00000000001`` -> ``1160000.0``), contrary to the
    no-rounding rule of §8.1; scoring therefore always starts from the raw token text.
    """
    return json.loads(raw_text, parse_float=Decimal, parse_constant=_reject_constant)


def schema_errors(doc_type: str, data: Any, schema: Mapping[str, Any] | None) -> list[str]:
    """Violations of the frozen output schema plus the scorer's own container contract."""
    if not isinstance(data, dict):
        return ["output is not a JSON object"]
    errs = validate_instance(schema, data) if schema else []
    if doc_type == "boq":
        lines = data.get("lines")
        if not isinstance(lines, list) or not all(isinstance(x, dict) for x in lines):
            errs.append("BoQ output must be an object with a 'lines' array of objects")
    return errs


def classify_output(
    doc_type: str, raw_text: str, schema: Mapping[str, Any] | None
) -> tuple[str, str | None]:
    """(outcome, error) for a model answer: ``ok`` | ``invalid_json`` | ``schema_error``.

    Shared by the runner (outcome at execution) and the scorer (re-derived on rescoring), so
    both apply the same frozen schema to the same raw text.
    """
    try:
        data = loads_exact(raw_text)
    except (ValueError, TypeError) as exc:
        return "invalid_json", f"not parseable JSON: {exc}"
    errs = schema_errors(doc_type, data, schema)
    if errs:
        return "schema_error", "; ".join(errs[:5])
    return "ok", None


def parse_output(
    doc_type: str, raw_text: str, schema: Mapping[str, Any] | None = None
) -> CallInput:
    """Parse a raw model output; unparseable or schema-invalid -> ``invalid_json`` (§10 row 2).

    ``schema`` is the frozen per-doc-type output schema; without it only the container contract
    is checked (contract = object; BoQ = object with a ``lines`` array of objects).
    """
    try:
        data = loads_exact(raw_text)
    except (ValueError, TypeError):
        return CallInput(failure="invalid_json")
    if schema_errors(doc_type, data, schema):
        return CallInput(failure="invalid_json")
    if doc_type == "contract":
        return CallInput(contract=data)
    lines = data.get("lines")
    if not isinstance(lines, list) or not all(isinstance(x, dict) for x in lines):
        return CallInput(failure="invalid_json")
    return CallInput(boq_lines=tuple(lines))


def accepts(field: str, gold: GoldValue, predicted_canonical: str) -> bool:
    """Is the normalised prediction the gold value (party fields: §8.3 core comparison)?"""
    if gold.canonical is None:
        return False
    if FIELD_KINDS[field] == "party":
        return party_accepts(gold.canonical, gold.accepted, predicted_canonical)
    return gold.accepts(predicted_canonical)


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
    elif pred is not None and accepts(field, gold, pred):
        return pred, grounded, ErrorCategory.NONE
    if pred is None:
        return pred, grounded, ErrorCategory.MISSING
    for f2, g2 in others:
        if g2.excluded or g2.not_present:
            continue
        p2 = normalize(f2, raw)
        if p2 is not None and accepts(f2, g2, p2):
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
    result = match_lines(
        gold_codes,
        [p.get("item_code") for p in call.boq_lines],
        [_has_line_values(p) for p in call.boq_lines],
    )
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
