"""System-extracted values -> canonical form (same normalisers as the annotator labels)."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from qurylys.evaluation.normalize import normalize


def _deadline_canonical(value: dict[str, Any]) -> str | None:
    kind = value.get("kind")
    if kind == "date" and isinstance(value.get("date"), str):
        return normalize("completion_deadline", f"DATE:{value['date']}")
    if kind == "duration":
        try:
            amount = int(value["amount"])
        except (KeyError, TypeError, ValueError):
            return None
        unit = value.get("unit")
        if unit == "year":
            return f"DUR:{amount * 12}:M:unspecified"
        if unit == "month":
            return f"DUR:{amount}:M:unspecified"
        if unit == "working_day":
            return f"DUR:{amount}:D:working"
        if unit == "calendar_day":
            return f"DUR:{amount}:D:calendar"
        if unit == "day":
            return f"DUR:{amount}:D:unspecified"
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
