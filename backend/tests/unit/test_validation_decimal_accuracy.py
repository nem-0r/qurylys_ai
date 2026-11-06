"""Exact financial outputs and weekday arithmetic, independent of ambient precision."""

from datetime import date, timedelta
from decimal import Decimal as D
from decimal import getcontext, localcontext

import pytest
from test_validation_rules import boq, by_rule, contract, item, total_row

from qurylys.validation import arithmetic, rules, vat
from qurylys.validation.config import DEFAULT_VAT_PERIODS, ValidationConfig
from qurylys.validation.money import dec_str, fmt_ru, quant2, ratio_quant2


@pytest.mark.parametrize("precision", [3, 28, 80])
def test_money_strings_never_round_significant_digits(precision: int) -> None:
    raw = "1160000.0000000000000000000001"
    with localcontext() as ctx:
        ctx.prec = precision
        assert dec_str(D(raw)) == raw
        assert fmt_ru(D(raw)) == "1 160 000,0000000000000000000001"
        assert dec_str(D("2.0000"), min_places=0) == "2"
        assert dec_str(D("-0.000")) == "0.00"
        assert ctx.prec == precision


@pytest.mark.parametrize("precision", [3, 28])
def test_exact_sum_carries_and_exponent_span_with_zero_tolerance(precision: int) -> None:
    with localcontext() as ctx:
        ctx.prec = precision
        expected = D("100000000000000000000.00000001")
        checked = arithmetic.check_sum(
            [D("99999999999999999999.99999999"), D("0.00000002")], expected, D(0)
        )
        assert checked.computed == expected and checked.within_tolerance
        assert checked.difference == 0
        tiny = arithmetic.check_sum([D("1E+100"), D("1E-100"), D("-1E+100")], D("1E-100"), D(0))
        assert tiny.computed == D("1E-100") and tiny.within_tolerance
        assert ctx.prec == precision


def test_line_difference_preserves_long_residual_and_tolerance_boundary() -> None:
    with localcontext() as ctx:
        ctx.prec = 3
        stated = D("0.0000000000000000000000000001")
        expected_difference = D("0.9999999999999999999999999999")
        result = arithmetic.check_line(D(1), D(1), stated, D(0))
        assert result.difference == expected_difference and not result.within_tolerance
        assert arithmetic.check_line(D(1), D(1), stated, expected_difference).within_tolerance


def test_cent_rounding_handles_large_coefficients_and_half_up() -> None:
    with localcontext() as ctx:
        ctx.prec = 3
        raw = "123456789012345678901234567890.125"
        assert quant2(D(raw)) == D("123456789012345678901234567890.13")
        assert quant2(D("-0.005")) == D("-0.01")
        assert quant2(D("1E-1000")) == D("0.00")


def test_real_boq_findings_keep_exact_computed_details_at_low_precision() -> None:
    with localcontext() as ctx:
        ctx.prec = 3
        result = rules.boq_findings(
            boq(item(1, "25", "12345.67", "308641.74")),
            ValidationConfig(line_tolerance=D(0), precision_aware=False),
        )
        (finding,) = by_rule(result, "boq.line_arithmetic.v1")
        assert finding.details["computed"] == "308641.75"
        assert finding.details["difference"] == "0.01"


def test_real_contract_comparison_and_vat_checks_are_precision_independent() -> None:
    with localcontext() as ctx:
        ctx.prec = 3
        document = boq(item(1, "1", "123456789.01", "123456789.01"), item(2, "1", "0.02", "0.02"))
        (finding,) = rules.compare_findings(
            contract("123456789.03", date(2025, 1, 1)), document, ValidationConfig()
        )
        assert finding.category == "document_inconsistency" and finding.severity == "info"
        assert finding.details["boq"]["computed_sum"] == "123456789.03"
        taxed = boq(
            total_row(1, "total", "123456789.00"), total_row(2, "vat", "15432098.63", "НДС 12.5%")
        )
        assert not by_rule(rules.boq_findings(taxed, ValidationConfig()), "boq.vat_rate.v1")


def test_working_days_match_weekday_calendar_for_each_start_day() -> None:
    """No public-holiday knowledge is asserted by this weekday-only oracle."""
    for start_offset in range(7):
        start = date(2025, 12, 22) + timedelta(days=start_offset)
        for amount in (0, 1, 2, 4, 5, 6, 10, 11):
            expected = start
            remaining = amount
            while remaining:
                expected += timedelta(days=1)
                if expected.weekday() < 5:
                    remaining -= 1
            assert (
                vat.deadline_end(
                    start, {"kind": "duration", "amount": amount, "unit": "working_day"}
                )
                == expected
            )


def test_one_working_day_does_not_invent_a_vat_boundary_crossing() -> None:
    start = date(2025, 12, 30)
    end = vat.deadline_end(start, {"kind": "duration", "amount": 1, "unit": "working_day"})
    assert end == date(2025, 12, 31)
    rates = vat.applicable_rates(start, end, DEFAULT_VAT_PERIODS)
    assert rates.certain and rates.rates == (D("0.12"),)


def test_global_context_is_not_changed() -> None:
    before = getcontext().copy()
    arithmetic.check_sum([D("1E+100"), D("1E-100")], D(0), D(0))
    assert getcontext().prec == before.prec
    assert getcontext().rounding == before.rounding


def test_ratio_rounds_exactly_once_at_half_cent() -> None:
    with localcontext() as ctx:
        ctx.prec = 3
        assert ratio_quant2(D("0.015"), D(3)) == D("0.01")
        assert ratio_quant2(D("-0.015"), D(3)) == D("-0.01")
        # Default-precision division would erase the below-half-cent residual.
        assert ratio_quant2(D("0.014999999999999999999999999999999"), D(3)) == D("0.00")
        assert ratio_quant2(D(1), D(3)) == D("0.33")


def test_unreasonable_exponents_are_rejected_before_expanding_workspace() -> None:
    for calculate in (
        lambda: dec_str(D("1E+1000000000")),
        lambda: arithmetic.exact_sum([D("1E-1000000000"), D(1)]),
        lambda: ratio_quant2(D(1), D("1E-1000000000")),
    ):
        with pytest.raises(ValueError, match="capacity"):
            calculate()


@pytest.mark.parametrize("amount", [True, -1, D("1.5"), "1.5"])
def test_invalid_duration_does_not_silently_truncate(amount: object) -> None:
    assert (
        vat.deadline_end(
            date(2025, 12, 30), {"kind": "duration", "amount": amount, "unit": "working_day"}
        )
        is None
    )
