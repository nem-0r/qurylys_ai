"""Exact Decimal checks. Tolerance semantics: a difference *equal* to the tolerance passes.

Rounding policy: ``quantity * unit_price`` is computed exactly (no rounding) and compared with
the stated total; ``|computed - stated| <= tolerance`` (default 0.01 per line) is accepted, so
a stated total rounded to the cent (3 x 0.335 = 1.005 stated as 1.00 or 1.01) never produces a
finding, while a real discrepancy of one cent more does."""

from __future__ import annotations

import re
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


# --------------------------------------------------------------------------- printed precision

_NUMBER_TOKEN = re.compile(r"\d[\d\s.,']*")
_HALF = Decimal("0.5")


def printed_decimal_places(raw: str | None, value: Decimal | None) -> int | None:
    """Decimal places the document printed for a number, read from its raw text.

    The last ``.`` or ``,`` counts as a decimal mark only if reading it so reproduces the stored
    ``value`` (so ``1.250`` stored as 1250 is a grouping mark: 0 places, and ``19634.388`` stored
    as 19634.388 is 3 places). When the raw text disagrees with the stored value (database
    rounding, odd OCR) the stored value's own scale is used. None when nothing is known."""
    if value is None or not value.is_finite():
        return None
    stored = max(0, -int(value.as_tuple().exponent))
    value = value.copy_abs()  # the sign is not part of the printed digits ("-6 833")
    if not raw:
        return stored
    m = _NUMBER_TOKEN.search(raw)
    if m is None:
        return stored
    token = re.sub(r"[\s.,']+$", "", m.group(0))
    marks = [i for i, ch in enumerate(token) if ch in ".,"]
    if not marks:
        digits = re.sub(r"\D", "", token)
        return 0 if digits and Decimal(digits) == value else stored
    last = marks[-1]
    fraction = re.sub(r"\D", "", token[last + 1 :])
    whole = re.sub(r"\D", "", token[:last])
    if fraction and whole:
        reading = Decimal(f"{whole}.{fraction}")
        if reading == value:
            return len(fraction)
        grouped = Decimal(whole + fraction)
        if grouped == value:
            return 0
        if abs(reading - value) <= Decimal(1).scaleb(-len(fraction)) / 2:
            return len(fraction)  # the column rounded a longer print; keep what was printed
    return stored


def half_unit(places: int) -> Decimal:
    """Half a unit of the last printed decimal place (0 places -> 0.5, 2 places -> 0.005)."""
    return _HALF.scaleb(-places)


@dataclass(frozen=True)
class PrecisionTolerance:
    """Allowed |computed - stated| = max(configured, total rounding + qty * price rounding +
    price * qty rounding). The terms are kept so a finding can explain itself."""

    allowed: Decimal
    configured: Decimal
    total_places: int | None
    price_places: int | None
    quantity_places: int | None
    total_term: Decimal
    price_term: Decimal
    quantity_term: Decimal


def line_precision_tolerance(
    *,
    quantity: Decimal,
    unit_price: Decimal,
    line_total: Decimal,
    quantity_raw: str | None,
    unit_price_raw: str | None,
    line_total_raw: str | None,
    configured: Decimal,
    total_scale: int = 1,
    price_scale: int = 1,
) -> PrecisionTolerance:
    """Tolerance for ``quantity * unit_price * price_scale`` vs ``line_total * total_scale``.

    Estimates round line totals to whole tenge and prices to the printed digits, so a total that
    is within half a unit of the printed last place of what the document could have rounded is
    not a discrepancy. A quantity printed without decimals is an exact count and adds no
    rounding term (otherwise ``1 x 100 = 105`` would hide behind "quantity may be 1.5")."""
    tp = printed_decimal_places(line_total_raw, line_total)
    if tp and line_total == line_total.to_integral_value():
        # "13 868,00": estimates round line totals to whole tenge and print the zero kopecks, so
        # all-zero decimals do not prove the total was computed to the kopeck.
        tp = 0
    pp = printed_decimal_places(unit_price_raw, unit_price)
    qp = printed_decimal_places(quantity_raw, quantity)
    total_term = half_unit(tp) * total_scale if tp is not None else Decimal(0)
    price_term = (
        exact_product(exact_product(quantity.copy_abs(), half_unit(pp)), Decimal(price_scale))
        if pp is not None
        else Decimal(0)
    )
    qty_term = (
        exact_product(exact_product(unit_price.copy_abs(), half_unit(qp)), Decimal(price_scale))
        if qp
        else Decimal(0)
    )
    allowed = max(configured, exact_sum([total_term, price_term, qty_term]))
    return PrecisionTolerance(allowed, configured, tp, pp, qp, total_term, price_term, qty_term)
