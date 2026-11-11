"""Annotation schemas: field vocabularies, value kinds and label validation helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from qurylys.evaluation.models import BOQ_ALL_FIELDS, CONTRACT_FIELDS
from qurylys.evaluation.normalize import FIELD_KINDS, normalize

CONTRACT_V1 = "contract_v1"
BOQ_V1 = "boq_v1"
SCHEMA_DOC_TYPE = {CONTRACT_V1: "contract", BOQ_V1: "boq"}

ROW_KIND = "row_kind"
BOQ_ROW_KINDS = ("item", "section", "subtotal", "total")
BOQ_LABEL_FIELDS = (ROW_KIND, *BOQ_ALL_FIELDS)  # row_kind is labelled but never scored

LINE_KEY_RE = re.compile(r"^p(\d{1,4}):r(\d{1,4})$")
CATEGORICAL_FIELDS = ("currency", "unit")
NOT_PRESENT_DECISION = "not_present_decision"  # pseudo-field: kappa of value/not_present/ambiguous


@dataclass(frozen=True)
class FieldSpec:
    name: str
    value_type: str  # string | date | decimal | party | currency | deadline | unit | enum
    scored: bool = True


_KIND_TO_TYPE = {
    "number_code": "string",
    "number_code_dot": "string",
    "date": "date",
    "deadline": "deadline",
    "decimal": "decimal",
    "currency": "currency",
    "party": "party",
    "unit": "unit",
    "description": "string",
}


def fields_for(schema: str) -> tuple[FieldSpec, ...]:
    if schema == CONTRACT_V1:
        return tuple(FieldSpec(f, _KIND_TO_TYPE[FIELD_KINDS[f]]) for f in CONTRACT_FIELDS)
    return (
        FieldSpec(ROW_KIND, "enum", scored=False),
        *(FieldSpec(f, _KIND_TO_TYPE[FIELD_KINDS[f]]) for f in BOQ_ALL_FIELDS),
    )


def field_names(schema: str) -> tuple[str, ...]:
    return tuple(f.name for f in fields_for(schema))


def parse_line_key(line_key: str) -> tuple[int, int] | None:
    """``p{page}:r{n}`` -> (page, n); None if malformed."""
    m = LINE_KEY_RE.match(line_key)
    if m is None:
        return None
    page, n = int(m[1]), int(m[2])
    return (page, n) if page >= 1 and n >= 1 else None


def label_canonical(field_name: str, raw_value: str) -> str | None:
    """Canonical form of an annotator's printed value, via the SAME normalisers the research
    evaluation applies to predictions. ``None`` = nothing left after normalisation (invalid)."""
    if field_name == ROW_KIND:
        value = raw_value.strip().lower()
        return value if value in BOQ_ROW_KINDS else None
    return normalize(field_name, raw_value)
