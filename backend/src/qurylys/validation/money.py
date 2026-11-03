"""Decimal formatting helpers (machine strings for JSON, RU display for explanations)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def quant2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def dec_str(value: Decimal, min_places: int = 2) -> str:
    """Plain decimal string with at least ``min_places`` fractional digits, no exponent."""
    s = format(value.normalize(), "f") if value != 0 else "0"
    if "." not in s:
        return s + "." + "0" * min_places if min_places else s
    head, frac = s.split(".")
    return f"{head}.{frac.ljust(min_places, '0')}"


def fmt_ru(value: Decimal) -> str:
    """'1 000 000,00' style: space-grouped, decimal comma."""
    s = dec_str(value)
    sign = "-" if s.startswith("-") else ""
    s = s.lstrip("-")
    head, _, frac = s.partition(".")
    groups: list[str] = []
    while head:
        groups.insert(0, head[-3:])
        head = head[:-3]
    return f"{sign}{' '.join(groups) or '0'},{frac}" if frac else f"{sign}{' '.join(groups)}"
