"""Exact Decimal checks. Tolerance semantics: a difference *equal* to the tolerance passes.

Rounding policy: ``quantity * unit_price`` is computed exactly (no rounding) and compared with
the stated total; ``|computed - stated| <= tolerance`` (default 0.01 per line) is accepted, so
a stated total rounded to the cent (3 x 0.335 = 1.005 stated as 1.00 or 1.01) never produces a
finding, while a real discrepancy of one cent more does."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext


@dataclass(frozen=True)
class LineCheck:
    computed: Decimal
    stated: Decimal
    difference: Decimal  # computed - stated
    within_tolerance: bool


def _exact_mul(a: Decimal, b: Decimal) -> Decimal:
    with localcontext() as ctx:  # never let the default 28-digit context round a product
        ctx.prec = max(ctx.prec, len(a.as_tuple().digits) + len(b.as_tuple().digits) + 2)
        return a * b


def check_line(
    quantity: Decimal, unit_price: Decimal, line_total: Decimal, tolerance: Decimal
) -> LineCheck:
    computed = _exact_mul(quantity, unit_price)
    diff = computed - line_total
    return LineCheck(computed, line_total, diff, abs(diff) <= tolerance)


def check_sum(parts: list[Decimal], stated: Decimal, tolerance_per_line: Decimal) -> LineCheck:
    """Sum of ``parts`` vs ``stated``; the tolerance grows with the number of lines."""
    computed = sum(parts, Decimal(0))
    diff = computed - stated
    allowed = tolerance_per_line * max(1, len(parts))
    return LineCheck(computed, stated, diff, abs(diff) <= allowed)
