"""Decimal formatting helpers (machine strings for JSON, RU display for explanations)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, Inexact, Rounded, localcontext

from qurylys.validation.arithmetic import MAX_CALC_DIGITS, decimal_precision

CENT = Decimal("0.01")


def quant2(value: Decimal) -> Decimal:
    decimal_precision([value])
    with localcontext() as ctx:
        ctx.prec = max(1, value.adjusted() + 4)
        if ctx.prec > MAX_CALC_DIGITS:
            raise ValueError("Cent-rounded value exceeds calculation capacity")
        ctx.Emax, ctx.Emin = max(ctx.Emax, MAX_CALC_DIGITS * 2), min(ctx.Emin, -MAX_CALC_DIGITS * 2)
        ctx.traps[Inexact] = ctx.traps[Rounded] = False
        return value.quantize(CENT, rounding=ROUND_HALF_UP)


def ratio_quant2(numerator: Decimal, denominator: Decimal) -> Decimal:
    """Exact rational division rounded once to cents, including half-cent ties.

    A repeating decimal quotient is never rounded before making the cent decision.
    Inputs/work are bounded by the same financial decimal policy as other checks.
    """
    decimal_precision([numerator])
    decimal_precision([denominator])
    if denominator == 0:
        raise ZeroDivisionError("Zero financial ratio denominator")
    if numerator.adjusted() - denominator.adjusted() + 4 > MAX_CALC_DIGITS:
        raise ValueError("Financial ratio exceeds calculation capacity")
    na, nb = numerator.as_integer_ratio()
    da, db = denominator.as_integer_ratio()
    top, bottom = na * db * 100, nb * da
    sign = int((top < 0) != (bottom < 0))
    cents, remainder = divmod(abs(top), abs(bottom))
    if remainder * 2 >= abs(bottom):
        cents += 1
    return Decimal((sign, tuple(int(digit) for digit in str(cents)), -2))


def dec_str(value: Decimal, min_places: int = 2) -> str:
    """Plain decimal string with at least ``min_places`` fractional digits, no exponent."""
    decimal_precision([value])
    s = format(value, "f") if value != 0 else "0"
    if "." not in s:
        return s + "." + "0" * min_places if min_places else s
    head, frac = s.split(".")
    frac = frac.rstrip("0").ljust(min_places, "0")
    return f"{head}.{frac}" if frac else head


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
