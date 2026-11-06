"""Shared in-memory data classes for the evaluation package.

Pure data: no database, no LLM. Row dataclasses declare their fields in exactly the column
order of the CSV they are exported to (ANALYSIS_PLAN §9); ``export.py`` asserts this.
Field and condition vocabularies follow RESEARCH_DESIGN §3.1 and ANALYSIS_PLAN §1.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

DOC_TYPES: tuple[str, ...] = ("contract", "boq")  # stratum_index = position (ANALYSIS_PLAN §5)

# RESEARCH_DESIGN §3.1
CONTRACT_FIELDS: tuple[str, ...] = (
    "contract_number",
    "contract_date",
    "customer",
    "contractor",
    "total_amount",
    "currency",
    "completion_deadline",
)
BOQ_ALL_FIELDS: tuple[str, ...] = (
    "item_code",
    "description",
    "unit",
    "quantity",
    "unit_price",
    "line_total",
)
# D18 (aligned to A6, D32, 2026-11-06): `description` is a primary BoQ field (6 fields),
# scored against condition-specific gold. Caveat: its gold text differs across conditions, so
# its paired difference partly reflects the gold-text change.
BOQ_PRIMARY_FIELDS: tuple[str, ...] = BOQ_ALL_FIELDS
# Sensitivity analysis (ANALYSIS_PLAN §7): BoQ macro without the condition-specific description.
BOQ_SENSITIVITY_FIELDS: tuple[str, ...] = tuple(f for f in BOQ_ALL_FIELDS if f != "description")
# ANALYSIS_PLAN §1: F_T
PRIMARY_FIELDS: Mapping[str, tuple[str, ...]] = {
    "contract": CONTRACT_FIELDS,
    "boq": BOQ_PRIMARY_FIELDS,
}
CONDITION_SPECIFIC_FIELDS: frozenset[str] = frozenset({"description"})

# ANALYSIS_PLAN §1: K, in this fixed order (column order of every condition matrix).
CONDITIONS: tuple[str, ...] = ("RU_S", "RU_V", "KZ_S", "KZ_V", "MIX_S", "MIX_V")
MACRO = "__macro__"  # ANALYSIS_PLAN §9 doc_condition_accuracy.csv field_name

_LANG_LONG = {"RU": "RU", "KZ": "KZ", "MIXED": "MIX", "MIX": "MIX"}
_TERM_LONG = {"STANDARD": "S", "VARIANT": "V", "S": "S", "V": "V"}


def parse_condition(name: str) -> str:
    """Map ``RU_STANDARD`` / ``MIXED_VARIANT`` / ``KZ_S`` to a code in ``CONDITIONS``."""
    lang, _, term = name.partition("_")
    if lang not in _LANG_LONG or term not in _TERM_LONG:
        raise ValueError(f"unknown condition {name!r}")
    return f"{_LANG_LONG[lang]}_{_TERM_LONG[term]}"


def condition_language(code: str) -> str:
    return {"RU": "RU", "KZ": "KZ", "MIX": "MIXED"}[code.split("_")[0]]


def condition_terminology(code: str) -> str:
    return "STANDARD" if code.endswith("_S") else "VARIANT"


@dataclass(frozen=True)
class GoldValue:
    """Gold for one scored unit (RESEARCH_DESIGN §7, §8.3).

    ``canonical`` is already in canonical form; ``None`` means NOT_PRESENT. ``accepted`` holds
    further accepted canonical forms (party-name forms, §8.3). ``excluded`` units (AMBIGUOUS,
    ANALYSIS_PLAN §1) are not scored at all.
    """

    canonical: str | None
    accepted: tuple[str, ...] = ()
    excluded: bool = False

    @property
    def not_present(self) -> bool:
        return self.canonical is None

    def accepts(self, predicted_canonical: str) -> bool:
        if self.canonical is None:
            return False
        return predicted_canonical == self.canonical or predicted_canonical in self.accepted


@dataclass(frozen=True)
class GoldLine:
    line_key: str
    values: Mapping[str, GoldValue]


@dataclass(frozen=True)
class ContractGold:
    values: Mapping[str, GoldValue]


@dataclass(frozen=True)
class BoqGold:
    lines: tuple[GoldLine, ...]


@dataclass(frozen=True)
class CallInput:
    """A parsed model output for one call (RESEARCH_DESIGN §10 scoring input).

    ``failure`` is ``"infra"`` (no output after retries) or ``"invalid_json"``; otherwise the
    call is valid and ``contract`` (record) or ``boq_lines`` carry the parsed prediction.
    """

    failure: Literal["infra", "invalid_json"] | None = None
    contract: Mapping[str, object] | None = None
    boq_lines: tuple[Mapping[str, object], ...] | None = None


# --- CSV row dataclasses (field order == ANALYSIS_PLAN §9 column order) -------------------


@dataclass(frozen=True)
class CallRow:
    experiment_id: str
    config_id: str
    run_id: str
    run_kind: str
    freeze_sha256: str
    call_id: str
    order_position: int
    sample_id: str
    doc_type: str
    condition: str
    language: str
    terminology: str
    repetition: int
    attempts: int
    outcome: str
    failure_kind: str | None
    finish_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    latency_ms: int | None
    rendered_prompt_sha256: str
    raw_text_sha256: str | None


@dataclass(frozen=True)
class FieldScoreRow:
    call_id: str
    sample_id: str
    doc_type: str
    condition: str
    language: str
    terminology: str
    repetition: int
    field_name: str
    line_key: str
    match_method: str
    gold_canonical: str
    gold_not_present: bool
    predicted_raw: str
    predicted_canonical: str | None
    grounded: bool | None
    is_correct: bool
    error_category: str
    scoring_version: str


@dataclass(frozen=True)
class SpuriousRow:
    call_id: str
    sample_id: str
    condition: str
    repetition: int
    n_pred_lines: int
    n_matched: int
    n_spurious: int


@dataclass(frozen=True)
class AgreementRow:
    doc_type: str
    field_name: str
    n_units: int
    n_agree: int
    pct_agreement: float
    cohen_kappa: float | None
    n_adjudicated: int
    n_excluded: int
