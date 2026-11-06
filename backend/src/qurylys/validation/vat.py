"""Dated VAT rate selection and contract-vs-BoQ amount variants (BP-06, D10)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from qurylys.validation.arithmetic import exact_product, exact_sum
from qurylys.validation.config import VatPeriod
from qurylys.validation.money import quant2, ratio_quant2


@dataclass(frozen=True)
class RateDecision:
    """``rates``: every rate that may apply. ``certain``: False when the rate depends on facts
    we do not have (date missing) or on a boundary the contract spans; the finding is then
    routed to expert review and all rates are tried."""

    rates: tuple[Decimal, ...]
    certain: bool
    reason: str  # date_missing | spans_boundary | single | deadline_unknown


def _distinct(periods: tuple[VatPeriod, ...]) -> tuple[Decimal, ...]:
    return tuple(dict.fromkeys(p.rate for p in periods))


def _add_months(d: date, months: int) -> date:
    idx = d.month - 1 + months
    year, month = d.year + idx // 12, idx % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def deadline_end(start: date | None, deadline: dict[str, Any] | None) -> date | None:
    """End date from the extracted deadline; working days mean Mon-Fri only.

    No jurisdictional holiday/working-Saturday calendar is inferred. Counting
    excludes the start date, matching the calendar-day duration convention.
    """
    if start is None or not deadline:
        return None
    kind = deadline.get("kind")
    try:
        if kind == "date":
            return date.fromisoformat(str(deadline["date"]))
        if kind == "duration":
            n, unit = int(deadline["amount"]), str(deadline["unit"])
            if (
                n < 0
                or isinstance(deadline["amount"], bool)
                or (not isinstance(deadline["amount"], str) and deadline["amount"] != n)
            ):
                return None
            if unit in ("day", "calendar_day"):
                return start + timedelta(days=n)
            if unit == "working_day":
                end = start
                if n and end.weekday() >= 5:
                    end += timedelta(days=7 - end.weekday())
                    n -= 1  # the first weekday after a weekend is workday one
                weeks, remaining = divmod(n, 5)
                end += timedelta(days=weeks * 7)
                for _ in range(remaining):  # at most four iterations, even for large durations
                    end += timedelta(days=1)
                    if end.weekday() >= 5:
                        end += timedelta(days=7 - end.weekday())
                return end
            if unit == "month":
                return _add_months(start, n)
            if unit == "year":
                return _add_months(start, 12 * n)
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
    return None


def applicable_rates(
    contract_date: date | None, end: date | None, periods: tuple[VatPeriod, ...]
) -> RateDecision:
    """Rates that can apply. A missing date, or a period [date, end] that crosses a rate
    boundary, yields all overlapping rates with ``certain=False`` (never a guess)."""
    if contract_date is None:
        return RateDecision(_distinct(periods), False, "date_missing")
    start = contract_date
    stop = end if end is not None and end >= start else start
    hit = tuple(
        dict.fromkeys(
            p.rate
            for p in periods
            if (p.valid_to is None or start < p.valid_to)
            and (p.valid_from is None or stop >= p.valid_from)
        )
    )
    if len(hit) > 1:
        return RateDecision(hit, False, "spans_boundary")
    if not hit:  # no period covers the date: configuration gap, try everything
        return RateDecision(_distinct(periods), False, "date_missing")
    later = any(p.valid_from is not None and p.valid_from > start for p in periods)
    return RateDecision(hit, True, "deadline_unknown" if end is None and later else "single")


@dataclass(frozen=True)
class Variant:
    code: str  # as_is | plus_vat | minus_vat
    basis: str  # computed_sum | stated_total | total_with_vat
    rate: Decimal | None
    value: Decimal

    @property
    def rate_dependent(self) -> bool:
        return self.rate is not None


def build_variants(
    computed_sum: Decimal | None,
    stated_total: Decimal | None,
    total_with_vat: Decimal | None,
    rates: tuple[Decimal, ...],
) -> list[Variant]:
    """Candidate contract amounts derived from the BoQ. Rate-independent variants come first."""
    bases: list[tuple[str, Decimal]] = [
        (name, v)
        for name, v in (
            ("computed_sum", computed_sum),
            ("stated_total", stated_total),
            ("total_with_vat", total_with_vat),
        )
        if v is not None
    ]
    out: list[Variant] = [Variant("as_is", name, None, v) for name, v in bases]
    for rate in rates:
        factor = exact_sum([Decimal(1), rate])
        for name, v in bases:
            if name != "total_with_vat":
                out.append(Variant("plus_vat", name, rate, quant2(exact_product(v, factor))))
            out.append(Variant("minus_vat", name, rate, ratio_quant2(v, factor)))
    return out
