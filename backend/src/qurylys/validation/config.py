"""Validation settings: tolerances and the dated VAT table (docs/DECISIONS.md D10)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

# Exact context-independent financial arithmetic and corrected weekday durations.
# Historical validation runs keep their original version and conclusions.
RULES_VERSION = "validation-2"


@dataclass(frozen=True)
class VatPeriod:
    """VAT rate valid for supply dates in ``[valid_from, valid_to)`` (open ends are None)."""

    valid_from: date | None
    valid_to: date | None
    rate: Decimal

    def contains(self, d: date) -> bool:
        return (self.valid_from is None or d >= self.valid_from) and (
            self.valid_to is None or d < self.valid_to
        )


# RK Tax Code No. 214-VIII: 12% before 2026-01-01, 16% from 2026-01-01 (D10).
DEFAULT_VAT_PERIODS: tuple[VatPeriod, ...] = (
    VatPeriod(None, date(2026, 1, 1), Decimal("0.12")),
    VatPeriod(date(2026, 1, 1), None, Decimal("0.16")),
)


@dataclass(frozen=True)
class ValidationConfig:
    """``line_tolerance``: absolute tolerance (money units) per BoQ line for
    ``quantity * unit_price`` vs ``line_total``; the same amount per line is allowed on sums
    (a sum of n lines may differ by ``n * line_tolerance``). A difference equal to the tolerance
    is accepted. ``compare_tolerance`` is the absolute tolerance of the contract-vs-BoQ
    comparison after VAT variants are rounded to 0.01. ``precision_aware``: the line tolerance is
    at least the rounding implied by the printed digits of quantity, price and total (estimates
    round totals to whole tenge); False keeps the configured absolute tolerance alone."""

    line_tolerance: Decimal = Decimal("0.01")
    compare_tolerance: Decimal = Decimal("0.01")
    precision_aware: bool = True
    vat_periods: tuple[VatPeriod, ...] = DEFAULT_VAT_PERIODS

    def as_json(self) -> dict[str, Any]:
        return {
            "line_tolerance": str(self.line_tolerance),
            "compare_tolerance": str(self.compare_tolerance),
            "precision_aware": self.precision_aware,
            "vat_periods": [
                {
                    "valid_from": p.valid_from.isoformat() if p.valid_from else None,
                    "valid_to": p.valid_to.isoformat() if p.valid_to else None,
                    "rate": str(p.rate),
                }
                for p in self.vat_periods
            ],
        }
