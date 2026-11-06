"""Exact Decimal checks. Tolerance semantics: a difference *equal* to the tolerance passes.

Rounding policy: ``quantity * unit_price`` is computed exactly (no rounding) and compared with
the stated total; ``|computed - stated| <= tolerance`` (default 0.01 per line) is accepted, so
a stated total rounded to the cent (3 x 0.335 = 1.005 stated as 1.00 or 1.01) never produces a
finding, while a real discrepancy of one cent more does."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext

# Far above the DB's 24/28-digit financial columns and bounded review values,
# but finite: malicious exponents must not request gigabytes of exact workspace.
MAX_CALC_DIGITS = 4096


def decimal_precision(values: Sequence[Decimal], carry_digits: int = 2) -> int:
    """Exact additive workspace including exponent gaps and a bounded carry allowance."""
    exponents: list[int] = []
    adjusted: list[int] = []
    for value in values:
        if not value.is_finite():
            raise ValueError("Financial calculations require finite decimals")
        digits, exponent = value.as_tuple().digits, value.as_tuple().exponent
        assert isinstance(exponent, int)
        if len(digits) + abs(exponent) > MAX_CALC_DIGITS:
            raise ValueError("Financial decimal exceeds exact calculation capacity")
        if value != 0:
            exponents.append(exponent)
            adjusted.append(value.adjusted())
    required = max(1, max(adjusted, default=0) - min(exponents, default=0) + 1 + carry_digits)
    if required > MAX_CALC_DIGITS:
        raise ValueError("Financial decimal exponent span exceeds exact calculation capacity")
    return required


def exact_sum(parts: Sequence[Decimal]) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = decimal_precision(parts, len(str(max(1, len(parts)))) + 2)
        ctx.Emax, ctx.Emin = max(ctx.Emax, MAX_CALC_DIGITS * 2), min(ctx.Emin, -MAX_CALC_DIGITS * 2)
        return sum(parts, Decimal(0))


def exact_difference(a: Decimal, b: Decimal) -> Decimal:
    return exact_sum([a, b.copy_negate()])


@dataclass(frozen=True)
class LineCheck:
    computed: Decimal
    stated: Decimal
    difference: Decimal  # computed - stated
    within_tolerance: bool


def exact_product(a: Decimal, b: Decimal) -> Decimal:
    decimal_precision([a])
    decimal_precision([b])
    with localcontext() as ctx:  # never let the default 28-digit context round a product
        ctx.prec = len(a.as_tuple().digits) + len(b.as_tuple().digits) + 2
        if ctx.prec > MAX_CALC_DIGITS:
            raise ValueError("Financial product exceeds exact calculation capacity")
        ctx.Emax, ctx.Emin = max(ctx.Emax, MAX_CALC_DIGITS * 2), min(ctx.Emin, -MAX_CALC_DIGITS * 2)
        product = a * b
        decimal_precision([product])
        return product


def check_line(
    quantity: Decimal, unit_price: Decimal, line_total: Decimal, tolerance: Decimal
) -> LineCheck:
    computed = exact_product(quantity, unit_price)
    diff = exact_difference(computed, line_total)
    return LineCheck(computed, line_total, diff, diff.copy_abs() <= tolerance)


def check_sum(parts: list[Decimal], stated: Decimal, tolerance_per_line: Decimal) -> LineCheck:
    """Sum of ``parts`` vs ``stated``; the tolerance grows with the number of lines."""
    computed = exact_sum(parts)
    diff = exact_difference(computed, stated)
    allowed = exact_product(tolerance_per_line, Decimal(max(1, len(parts))))
    return LineCheck(computed, stated, diff, diff.copy_abs() <= allowed)
