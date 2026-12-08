"""Annotation schemas: field vocabularies, value kinds and label validation helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from qurylys.evaluation.models import BOQ_ALL_FIELDS, CONTRACT_FIELDS
from qurylys.evaluation.normalize import (
    CURRENCY_ALIASES,
    FIELD_KINDS,
    base_clean,
    fold_text,
    normalize,
    parse_decimal,
)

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


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_CURRENCY = re.compile(r"^[A-Z]{3}$")
# Exactly the normaliser's duration grammar (evaluation.normalize._DUR_CANON): an exact decimal
# amount, unit D/W/M/Y, no unit conversion.
_DURATION_CANON = re.compile(r"^DUR:\d+(?:\.\d+)?:[DWMY]:(?:calendar|working|unspecified)$")
_ISO_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_DATE_HINT = "dd.mm.yyyy, yyyy-mm-dd or '15 марта 2025' / '2025 жылғы 15 наурыз'"


def _valid_iso_date(value: str) -> bool:
    # Normalisation preserves unrecognised text for exact-match scoring. An
    # impossible ISO-shaped date can therefore survive unchanged; shape alone
    # must not admit it as a human gold label. Keep frozen normalisers intact.
    if _ISO_MONTH.fullmatch(value):  # month-precision date the normaliser can emit
        return int(value[:4]) >= 1
    if not _ISO_DATE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def value_error(field_name: str, raw_value: str, canonical: str) -> tuple[str, str] | None:
    """Type check of a flag=value label against the field's value type, using the SAME
    normalisers as extraction. Returns ``(code, message)`` or ``None`` when acceptable.
    Free-text types (party, codes, unit, description) accept anything non-empty."""
    kind = FIELD_KINDS.get(field_name)
    if kind == "date":
        if not _valid_iso_date(canonical):
            return "invalid-date", f"not a date; expected {_DATE_HINT}"
    elif kind == "decimal":
        if parse_decimal(raw_value) is None:
            return "invalid-amount", "not a number; expected e.g. 1 250 000,50 or 1250000.5"
    elif kind == "currency":
        key = fold_text(raw_value).replace(".", "").replace(" ", "")
        if key not in CURRENCY_ALIASES and not _ISO_CURRENCY.match(base_clean(raw_value)):
            return "invalid-currency", "expected KZT/тенге/теңге/₸ or a 3-letter ISO 4217 code"
    elif kind == "deadline":
        date_part = canonical.removeprefix("DATE:") if canonical.startswith("DATE:") else None
        if not (
            (date_part is not None and _valid_iso_date(date_part))
            or _DURATION_CANON.match(canonical)
        ):
            return (
                "invalid-deadline",
                f"expected a date ({_DATE_HINT}) or a duration like '90 календарных дней'",
            )
    return None
