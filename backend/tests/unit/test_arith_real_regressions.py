"""Line-arithmetic false errors found on the real public corpus (reprocess 9, 44 errors left).

Each case keeps the printed cells of a real estimate line; values are public and generic.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal as D

from test_cost_components import _lines
from test_validation_precision import arith, line

from qurylys.document_processing.tables.numbers import (
    infer_group_separator,
    parse_number,
    resolve_grouped,
)
from qurylys.validation import arithmetic, rules

# ------------------------------------------------------------------ whole-tenge totals


def test_total_printed_with_zero_kopecks_may_be_rounded_to_whole_tenge() -> None:
    # 9 x 61 789,29 = 556 103,61; the estimate prints 556 104,00
    assert not arith(line(1, "9", "61 789,29", "556 104,00"))
    assert not arith(line(2, "1", "13 867,86", "13 868,00"))


def test_zero_kopecks_do_not_hide_a_real_mismatch() -> None:
    (f,) = arith(line(1, "1", "100,00", "105,00"))
    assert f.severity == "error"


# ------------------------------------------------------------------ negative values


def test_printed_places_ignore_the_sign() -> None:
    assert arithmetic.printed_decimal_places("-6 833", D("-6833.0000")) == 0
    assert arithmetic.printed_decimal_places("-0,41328", D("-0.41328")) == 5


def test_negative_line_rounded_to_whole_tenge_is_not_a_mismatch() -> None:
    # -0,41328 x 16 533 = -6 832,76; printed -6 833
    assert not arith(line(1, "-0,41328", "16 533", "-6 833"))


# ------------------------------------------------------------------ column-scale rounding


def test_quantity_rounded_by_the_column_scale_is_checked_with_printed_digits() -> None:
    # "0,0004805" is stored as 0.000481 (NUMERIC(20,6)); 0,0004805 x 642 114 = 308,54 ~ 308,52
    ln = replace(
        line(1, "0,0004805", "642 114", "308,52", flags=("numeric_scale_rounded:quantity",)),
        quantity=D("0.000481"),
    )
    assert rules.unrounded(ln, "quantity", ln.quantity) == D("0.0004805")
    assert not arith(ln)


def test_printed_digits_are_ignored_when_they_do_not_round_to_the_stored_value() -> None:
    ln = replace(
        line(1, "0,0009999", "642 114", "308,52", flags=("numeric_scale_rounded:quantity",)),
        quantity=D("0.000481"),
    )
    assert rules.unrounded(ln, "quantity", ln.quantity) == D("0.000481")


def test_unflagged_quantity_is_used_as_stored() -> None:
    ln = line(1, "0,0004805", "642 114", "308,52")
    assert rules.unrounded(ln, "quantity", D("0.000481")) == D("0.000481")


# ------------------------------------------------------------------ separator style


def test_leading_zero_is_never_a_thousands_group() -> None:
    assert not parse_number("0,089").ambiguous
    assert parse_number("0,089").value == D("0.089")
    assert resolve_grouped("0,089", ",") is None
    assert resolve_grouped("0.089", ".") is None


def test_dot_decimals_prove_comma_groups() -> None:
    # quantities "0.3068", "15.1688", "4.41"; totals "2,596", "1,456": comma is the grouping
    assert infer_group_separator(["0.3068", "15.1688", "4.41", "2,596", "1,456"]) == ","
    assert infer_group_separator(["0,3068", "15,1688", "4,41", "2.596"]) == "."


def test_mixed_decimal_marks_keep_values_ambiguous() -> None:
    assert infer_group_separator(["0.3068", "15.1688", "4.41", "2,5"]) is None


def _row(code: str, qty: str, price: str, total: str) -> list[str]:
    return [code, "Автомобили бортовые", "маш.-ч", qty, price, total]


def test_boq_lines_resolve_comma_groups_from_dot_decimals() -> None:
    got = _lines(
        [
            _row("01", "0.3068", "8461", "2,596"),
            _row("02", "15.1688", "96", "1,456"),
            _row("03", "4.41", "286", "1,261"),
            _row("04", "0.089", "13872", "1,235"),
        ]
    )
    assert [g.line_total for g in got] == [D("2596"), D("1456"), D("1261"), D("1235")]
    assert got[-1].quantity == D("0.089")
    assert not any(f.startswith("ambiguous") for g in got for f in g.flags)


# ------------------------------------------------------------------ column bleed


def test_price_groups_cut_into_the_quantity_cell_are_moved_back() -> None:
    from qurylys.extraction.rules.boq import split_bled_quantity

    assert split_bled_quantity("4 105", "504 379,86", "422017519") == ("4", "105 504 379,86")
    assert split_bled_quantity("1 112", "275 724,32", "112275724") == ("1", "112 275 724,32")


def test_consistent_or_unreconcilable_rows_are_never_repaired() -> None:
    from qurylys.extraction.rules.boq import split_bled_quantity

    assert split_bled_quantity("1 250", "100", "125 000") is None  # already consistent
    assert split_bled_quantity("4 105", "504 379,86", "999") is None  # no split reconciles
    assert split_bled_quantity("12", "100", "1300") is None  # quantity not grouped


def test_boq_line_carries_the_repair_flag_and_keeps_the_raw_cells() -> None:
    got = _lines([["01", "Канализационный насос", "шт", "4 105", "504 379,86", "422017519"]])
    (ln,) = got
    assert (ln.quantity, ln.unit_price) == (D("4"), D("105504379.86"))
    assert "column_bleed_repaired:quantity" in ln.flags
    assert ln.cells["quantity"].text == "4 105"  # the printed cell stays as it was read


def test_price_groups_cut_into_the_total_cell_are_moved_back() -> None:
    from qurylys.extraction.rules.boq import split_bled_total

    assert split_bled_total("4", "40", "231 160 924") == ("40 231", "160 924")
    assert split_bled_total("4", "40", "160") is None  # consistent already
    assert split_bled_total("1", "5", "7 000 000") is None  # nothing reconciles

    got = _lines([["229", "Фланец плоский", "шт.", "4", "40", "231 160 924"]])
    (ln,) = got
    assert (ln.unit_price, ln.line_total) == (D("40231"), D("160924"))
    assert "column_bleed_repaired:line_total" in ln.flags
    assert ln.cells["line_total"].text == "231 160 924"
