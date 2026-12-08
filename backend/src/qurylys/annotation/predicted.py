"""System-extracted values -> canonical form (same normalisers as the annotator labels)."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any

from qurylys.evaluation.normalize import normalize

# extraction unit -> (normaliser unit letter, kind). No unit conversion (1 year != 12 months).
_EXTRACTED_UNITS: dict[str, tuple[str, str]] = {
    "year": ("Y", "unspecified"),
    "month": ("M", "unspecified"),
    "week": ("W", "unspecified"),
    "working_day": ("D", "working"),
    "calendar_day": ("D", "calendar"),
    "day": ("D", "unspecified"),
}


_MAX_AMOUNT_EXPONENT = 18  # no contract amount has more digits; bounds format(d, "f")


def _amount_text(amount: Any) -> str | None:
    """Exact decimal text of an extracted amount (never truncated, never float-repr noise)."""
    if isinstance(amount, bool) or not isinstance(amount, int | float | str | Decimal):
        return None
    try:
        d = Decimal(str(amount).strip().replace(",", "."))
    except InvalidOperation:
        return None
    if not d.is_finite() or d < 0 or abs(d.adjusted()) > _MAX_AMOUNT_EXPONENT:
        return None  # e.g. "1e999999999" from a model would expand to a gigantic string
    return format(d, "f")


def _deadline_canonical(value: dict[str, Any]) -> str | None:
    kind = value.get("kind")
    if kind == "date" and isinstance(value.get("date"), str):
        return normalize("completion_deadline", f"DATE:{value['date']}")
    if kind == "duration":
        mapped = _EXTRACTED_UNITS.get(str(value.get("unit")))
        amount = _amount_text(value.get("amount"))
        if mapped is None or amount is None:
            return None
        unit, dkind = mapped
        # The normaliser's own canonical builder formats the amount, so extraction and
        # annotator labels cannot diverge.
        canonical = normalize("completion_deadline", f"DUR:{amount}:{unit}:{dkind}")
        return canonical if canonical is not None and canonical.startswith("DUR:") else None
    return None


def extracted_canonical(
    field_name: str, normalized_value: str | None, raw_value: str | None
) -> str | None:
    """Canonical value of an ``ExtractedField`` (``None`` = the system found nothing)."""
    text = normalized_value if normalized_value is not None else raw_value
    if text is None or not text.strip():
        return None
    parsed: Any = text
    if text.lstrip().startswith("{"):
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = text
    if isinstance(parsed, dict) and field_name == "completion_deadline":
        return _deadline_canonical(parsed)
    return normalize(field_name, parsed)


def predicted_decimal(value: Decimal | None, field_name: str) -> str | None:
    return None if value is None else normalize(field_name, value)
