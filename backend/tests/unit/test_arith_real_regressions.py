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
    # the cut tail makes the total cell an invalid grouping on its own
    assert split_bled_total("1", "69", "251 69 251") == ("69 251", "69 251")
    assert split_bled_total("1", "69", "251 69 999") is None

    got = _lines([["229", "Фланец плоский", "шт.", "4", "40", "231 160 924"]])
    (ln,) = got
    assert (ln.unit_price, ln.line_total) == (D("40231"), D("160924"))
    assert "column_bleed_repaired:line_total" in ln.flags
    assert ln.cells["line_total"].text == "231 160 924"


# ------------------------------------------------------------------ sums (reprocess 11)


def test_repeated_subtotal_with_nothing_to_add_is_not_checked() -> None:
    from test_validation_rules import boq, by_rule, total_row

    from qurylys.validation.config import ValidationConfig

    cfg = ValidationConfig()
    # "ИТОГО ПО РАЗДЕЛУ 1" -> "ВСЕГО" -> labour-norm subline -> "ИТОГО ПО РАЗДЕЛУ 1" again
    from test_validation_rules import item

    norm = item(4, None, None, None, flags=("resource_subline", "labour_norm"))
    doc = boq(
        line(1, "2", "50,00", "100,00"),
        total_row(2, "subtotal", "100.00"),
        total_row(3, "total", "100.00"),
        norm,
        total_row(5, "subtotal", "100.00"),
    )
    assert not by_rule(rules.boq_findings(doc, cfg), "boq.subtotal.v1")
    # a subtotal over real items that disagrees is still an error
    bad = boq(line(1, "2", "50,00", "100,00"), total_row(2, "subtotal", "150.00"))
    assert by_rule(rules.boq_findings(bad, cfg), "boq.subtotal.v1")


def test_several_different_grand_totals_skip_the_document_sum() -> None:
    from test_validation_rules import boq, by_rule, total_row

    from qurylys.validation.config import ValidationConfig

    doc = boq(
        line(1, "1", "100,00", "100,00"),
        total_row(2, "total", "100.00", "ВСЕГО ПО СМЕТЕ:"),
        line(3, "1", "50,00", "50,00"),
        total_row(4, "total", "50.00", "ВСЕГО ПО СМЕТЕ:"),
    )
    drafts = rules.boq_findings(doc, ValidationConfig())
    assert not by_rule(drafts, "boq.sum_total.v1")
    (skip,) = by_rule(drafts, "boq.sum_skipped.v1")
    assert skip.severity == "info" and skip.details["reason"] == "multiple_totals"


def test_ndcs_resource_rows_are_sublines_of_the_priced_work() -> None:
    def r(code: str, desc: str, unit: str, qty: str, price: str, total: str) -> list[str]:
        return [code, desc, unit, qty, price, total]

    got = _lines(
        [
            r(
                "1146-0401-0107",
                "Перекрытия монолитные. Разборка",
                "м3",
                "205.83",
                "96 267",
                "19 814 637",
            ),
            r(
                "2.1.1 006-0133",
                "Затраты труда рабочих",
                "чел.-ч",
                "2 415.950208",
                "5 006",
                "12 094 247",
            ),
            r(
                "2.2.1 315-102-0102",
                "Компрессоры передвижные",
                "маш.-ч",
                "816.074784",
                "8 569",
                "6 992 945",
            ),
            r("2.3.1 217-605-0108", "Ацетилен технический", "м3", "53.5158", "5 628", "301 187"),
        ]
    )
    assert "resource_subline" not in got[0].flags
    assert all("resource_subline" in g.flags for g in got[1:])


# ------------------------------------------------------------------ dash placeholders


def test_dash_of_an_empty_neighbouring_column_is_dropped_from_the_value() -> None:
    from qurylys.extraction.rules.boq import drop_dash_placeholders

    assert drop_dash_placeholders("-- 8928") == "8928"
    assert drop_dash_placeholders("8 928 --") == "8 928"
    assert drop_dash_placeholders("--") is None  # an empty cell stays empty
    assert drop_dash_placeholders("-6 833") is None  # a minus sign is not a placeholder
    assert drop_dash_placeholders("- 6 833") is None
    assert drop_dash_placeholders("-- --") is None

    (ln,) = _lines([["Прайс-лист", "ГАЗ СПБТ В ТАЛОНАХ", "кг", "40", "223,21", "-- 8928"]])
    assert ln.line_total == D("8928")
    assert "dash_placeholder_dropped:line_total" in ln.flags
    assert ln.cells["line_total"].text == "-- 8928"


# ------------------------------------------------------------------ text over numeric columns


def test_label_spread_over_numeric_columns_is_text_not_unparseable_numbers() -> None:
    got = _lines(
        [
            ["", "", "", "Металл для защиты", "кабеля на опоре", ""],
            ["01", "Хомут", "шт", "2", "100", "200"],
        ]
    )
    assert not any(f.startswith("unparseable") for g in got for f in g.flags)
    assert any("Металл для защиты кабеля на опоре" in (g.description or "") for g in got)
    priced = [g for g in got if g.line_total is not None]
    assert [(g.item_code, g.line_total) for g in priced] == [("01", D("200"))]


# ------------------------------------------------------------------ quantity statements


def test_a_table_without_price_columns_is_not_a_line_by_line_missing_value() -> None:
    from test_validation_rules import boq, by_rule

    from qurylys.validation.config import ValidationConfig

    def qty_only(row: int) -> object:
        ln = replace(line(row, "4927,72", "1,00", "1,00"), unit_price=None, line_total=None)
        cells = {
            r: {"text": "x", "bbox": None, "page_no": 1}
            for r in ("description", "unit", "quantity")
        }
        return replace(ln, unit_price_raw=None, line_total_raw=None, cells=cells)

    drafts = rules.boq_findings(boq(qty_only(1), qty_only(2)), ValidationConfig())
    (f,) = by_rule(drafts, "boq.missing_value.v1")
    assert f.severity == "info" and f.details["missing_columns"] == ["unit_price", "line_total"]
    assert f.details["rows"] == 2


def test_an_empty_cell_of_an_existing_column_is_still_a_missing_value() -> None:
    from test_validation_rules import boq, by_rule

    from qurylys.validation.config import ValidationConfig

    ln = replace(line(1, "2", "1,00", "1,00"), line_total=None, line_total_raw=None)
    cells = {
        r: {"text": "", "bbox": None, "page_no": 1}
        for r in ("description", "unit", "quantity", "unit_price", "line_total")
    }
    drafts = rules.boq_findings(boq(replace(ln, cells=cells)), ValidationConfig())
    (f,) = by_rule(drafts, "boq.missing_value.v1")
    assert f.severity == "warning" and f.details["missing"] == ["line_total"]


# ------------------------------------------------------------------ ambiguity by arithmetic


def _row6(qty: str, price: str, total: str) -> list[str]:
    return ["1101-0102-0302", "Разработка грунта", "м3", qty, price, total]


def test_ambiguous_quantity_is_resolved_when_one_reading_reconciles() -> None:
    (dec,) = _lines([_row6("6,912", "1 000", "6 912")])
    assert dec.quantity == D("6.912")
    assert "ambiguous:quantity" not in dec.flags
    assert "ambiguity_resolved_by_arithmetic:quantity" in dec.flags

    (grp,) = _lines([_row6("6,912", "10", "69 120")])
    assert grp.quantity == D("6912")
    assert "ambiguity_resolved_by_arithmetic:quantity" in grp.flags


def test_ambiguity_stays_when_nothing_or_both_reconcile() -> None:
    (none,) = _lines([_row6("6,912", "10", "5")])
    assert "ambiguous:quantity" in none.flags
    (no_price,) = _lines([["1", "Работа", "м3", "6,912", "", "6 912"]])
    assert "ambiguous:quantity" in no_price.flags


def test_document_with_decimal_commas_and_space_groups_reads_ambiguous_cells_as_decimal() -> None:
    from qurylys.document_processing.tables.numbers import infer_decimal_mark

    assert infer_decimal_mark(["22,5", "0,25", "7 975", "130,08", "6,912"]) == ","
    assert infer_decimal_mark(["22,5", "0,25", "130,08", "1,545,281"]) is None  # comma groups too
    got = _lines(
        [
            ["1", "Работа", "м3", "22,5", "7 975", "179 438"],
            ["2", "Работа", "м3", "0,25", "1 000", "250"],
            ["3", "Работа", "м3", "130,08", "100", "13 008"],
            ["4", "Ресурс", "т", "6,912", "", ""],
        ]
    )
    assert got[-1].quantity == D("6.912")
    assert "ambiguous:quantity" not in got[-1].flags
    assert "decimal_mark_resolved:quantity" in got[-1].flags


def test_short_row_keeps_its_table_columns_as_empty_cells() -> None:
    got = _lines(
        [
            ["1", "Работа", "шт", "3", "10", "30"],
            ["2", "Работа", "шт", "3"],  # trailing cells lost (ragged OCR row)
        ]
    )
    short = got[-1]
    assert {"unit_price", "line_total"} <= set(short.cells)
    assert short.cells["line_total"].text == ""


def test_no_arithmetic_resolution_with_a_pricing_base() -> None:
    (ln,) = _lines([["1", "Болты", "1000 шт", "6,912", "5 000", "34 560"]])
    assert "ambiguity_resolved_by_arithmetic:quantity" not in ln.flags
