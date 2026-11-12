"""Precision-aware line arithmetic, subline exclusion, duplicate definition, unit normalizer.

All values are synthetic."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal as D

import pytest
from test_validation_rules import boq, by_rule, item, total_row

from qurylys.document_processing.tables.units import normalize_unit
from qurylys.validation import arithmetic, rules
from qurylys.validation.config import ValidationConfig
from qurylys.validation.model import LineIn

CFG = ValidationConfig()


def line(
    row: int,
    qty: str,
    price: str,
    total: str,
    *,
    flags: tuple[str, ...] = (),
    code: str | None = None,
    desc: str = "Работа",
    section: str | None = None,
) -> LineIn:
    """Build an item whose values are parsed from RU-formatted raw text."""
    base = item(row, None, None, None, code=code, desc=desc, flags=flags)

    def parse(raw: str) -> D:
        return D(raw.replace(" ", "").replace(",", "."))

    return replace(
        base,
        quantity=parse(qty),
        unit_price=parse(price),
        line_total=parse(total),
        quantity_raw=qty,
        unit_price_raw=price,
        line_total_raw=total,
        section=section,
    )


def arith(*lines: LineIn, cfg: ValidationConfig = CFG) -> list:  # type: ignore[type-arg]
    return by_rule(rules.boq_findings(boq(*lines), cfg), "boq.line_arithmetic.v1")


# ------------------------------------------------------------------ printed places


@pytest.mark.parametrize(
    ("raw", "value", "places"),
    [
        ("19634", "19634", 0),
        ("19 634,388", "19634.388", 3),
        ("1 250,00", "1250.00", 2),
        ("1.250", "1250", 0),  # grouping mark, stored as a whole number
        ("1.250", "1.250", 3),
        ("12,5", "12.5", 1),
        ("0,00125", "0.00125", 5),
    ],
)
def test_printed_decimal_places_follow_raw_text(raw: str, value: str, places: int) -> None:
    assert arithmetic.printed_decimal_places(raw, D(value)) == places


def test_printed_places_fall_back_to_stored_scale_without_raw() -> None:
    assert arithmetic.printed_decimal_places(None, D("12.340")) == 3
    assert arithmetic.printed_decimal_places("", None) is None


# ------------------------------------------------------------------ line arithmetic


def test_total_rounded_to_whole_tenge_is_not_a_mismatch() -> None:
    # 12,345 x 1 590,50 = 19 634,388 ... printed 19 634
    assert not arith(line(1, "12,345", "1 590,50", "19 634"))


def test_price_rounded_to_printed_digits_is_not_a_mismatch() -> None:
    # 1000 x 12,35 = 12 350; the price stands for 12.345..12.355 -> total 12 345..12 355
    assert not arith(line(1, "1000", "12,35", "12 354"))


def test_real_five_percent_mismatch_is_still_an_error() -> None:
    (f,) = arith(line(1, "100", "1 000,00", "105 000"))
    assert (f.category, f.severity) == ("arithmetic_mismatch", "error")
    assert f.expected == D("100000.00") and f.actual == D("105000")


def test_integer_quantity_is_exact_and_adds_no_rounding_term() -> None:
    (f,) = arith(line(1, "1", "100,00", "105,00"))
    assert f.severity == "error"
    assert f.details["tolerance_parts"]["quantity_rounding"] == "0.00"


def test_finding_explains_expected_actual_and_tolerance() -> None:
    (f,) = arith(line(1, "10,5", "100,00", "1 100"))
    parts = f.details["tolerance_parts"]
    assert f.details["computed"] == "1050.00" and f.details["stated"] == "1100.00"
    assert parts["printed_places"] == {"line_total": 0, "unit_price": 2, "quantity": 1}
    # 0.5 (total) + 10.5 x 0.005 (price) + 100 x 0.05 (quantity)
    assert D(f.details["tolerance"]) == D("0.5") + D("0.0525") + D("5")
    assert "округление печатных значений" in f.explanation
    assert "1 050,00" in f.explanation and "1 100,00" in f.explanation


def test_tolerance_never_goes_below_the_configured_one() -> None:
    cfg = ValidationConfig(line_tolerance=D("2"))
    assert not arith(line(1, "1", "10,00", "11,50"), cfg=cfg)


def test_precision_awareness_can_be_switched_off() -> None:
    strict = ValidationConfig(precision_aware=False)
    assert arith(line(1, "12,345", "1 590,50", "19 634"), cfg=strict)


def test_thousand_evidence_downgrades_to_review_without_touching_values() -> None:
    ln = line(1, "10", "5 000,00", "50,00", flags=("cost_unit:thousand",))
    (f,) = arith(ln)
    assert (f.category, f.severity) == ("requires_review", "warning")
    assert f.details["scale_reading"] == "total_in_thousands"
    assert f.expected == D("50000.00") and f.actual == D("50.00")
    assert "тыс. тенге" in f.explanation
    assert ln.line_total == D("50.00")  # stored value untouched


def test_price_in_thousands_reading() -> None:
    ln = line(1, "10", "5,00", "50 000,00", flags=("cost_unit:thousand",))
    (f,) = arith(ln)
    assert f.category == "requires_review" and f.details["scale_reading"] == "price_in_thousands"


def test_thousand_ratio_without_evidence_stays_an_error_with_a_hint() -> None:
    (f,) = arith(line(1, "10", "5 000,00", "50,00"))
    assert (f.category, f.severity) == ("arithmetic_mismatch", "error")
    assert f.details["scale_hint"] == "total_in_thousands"
    assert f.details["scale_evidence"] is False


def test_thousand_evidence_with_real_mismatch_stays_an_error() -> None:
    (f,) = arith(line(1, "10", "5 000,00", "77,00", flags=("cost_unit:thousand",)))
    assert (f.category, f.severity) == ("arithmetic_mismatch", "error")


# ------------------------------------------------------------------ sublines


def test_resource_subline_is_excluded_from_missing_value_and_arithmetic() -> None:
    sub = replace(
        line(2, "2", "10,00", "999,00", flags=("resource_subline",)),
        unit_raw=None,
        quantity_raw=None,
    )
    drafts = rules.boq_findings(boq(line(1, "1", "10,00", "10,00"), sub), CFG)
    assert not by_rule(drafts, "boq.missing_value.v1")
    assert not by_rule(drafts, "boq.line_arithmetic.v1")


def test_resource_subline_does_not_double_count_in_total_and_subtotal() -> None:
    parent = line(1, "1", "100,00", "100,00")
    sub = line(2, "1", "60,00", "60,00", flags=("resource_subline",))
    total = total_row(3, "total", "100.00")
    drafts = rules.boq_findings(boq(parent, sub, total), CFG)
    assert not by_rule(drafts, "boq.sum_total.v1")
    sub_total = total_row(3, "subtotal", "100.00")
    assert not by_rule(rules.boq_findings(boq(parent, sub, sub_total), CFG), "boq.subtotal.v1")


def test_a_real_sum_mismatch_is_still_reported_with_sublines_present() -> None:
    parent = line(1, "1", "100,00", "100,00")
    sub = line(2, "1", "60,00", "60,00", flags=("resource_subline",))
    drafts = rules.boq_findings(boq(parent, sub, total_row(3, "total", "160.00")), CFG)
    assert by_rule(drafts, "boq.sum_total.v1")


def test_text_only_row_is_not_an_item_with_missing_values() -> None:
    row = replace(
        item(1, None, None, None, desc="К = 1,25"),
        unit_raw=None,
        unit_normalized=None,
    )
    drafts = rules.boq_findings(boq(row, line(2, "1", "1,00", "1,00")), CFG)
    assert not by_rule(drafts, "boq.missing_value.v1")


def test_item_with_some_values_still_reports_missing_ones() -> None:
    row = replace(item(1, "5", None, "50.00"), unit_price_raw=None)
    drafts = rules.boq_findings(boq(row), CFG)
    (f,) = by_rule(drafts, "boq.missing_value.v1")
    assert f.details["missing"] == ["unit_price"]


# ------------------------------------------------------------------ duplicates


def dup(*lines: LineIn) -> list:  # type: ignore[type-arg]
    return by_rule(rules.boq_findings(boq(*lines), CFG), "boq.duplicate_code.v1")


def test_same_code_description_section_is_a_duplicate() -> None:
    a = line(1, "1", "1,00", "1,00", code="ЭСН 1-2", desc="Разработка  грунта", section="Раздел 1")
    b = line(2, "1", "1,00", "1,00", code="ЭСН 1-2", desc="разработка грунта", section="Раздел 1")
    (f,) = dup(a, b)
    assert f.details["rows"] == [1, 2]


def test_same_code_in_other_section_or_description_is_not_a_duplicate() -> None:
    a = line(1, "1", "1,00", "1,00", code="K1", desc="Работа А", section="Раздел 1")
    b = line(2, "1", "1,00", "1,00", code="K1", desc="Работа А", section="Раздел 2")
    c = line(3, "1", "1,00", "1,00", code="K1", desc="Работа Б", section="Раздел 1")
    assert not dup(a, b, c)


def test_a_code_recurring_with_other_volumes_is_not_a_duplicate() -> None:
    # the same work in two places of an estimate, or a resource used by two works
    a = line(1, "22,5", "7 975,00", "179 437,50", code="1101-0102-0302", desc="Разработка грунта")
    b = line(2, "130", "7 975,00", "1 036 750,00", code="1101-0102-0302", desc="Разработка грунта")
    assert not dup(a, b)


def test_rows_without_values_are_not_duplicates() -> None:
    a = replace(line(1, "1", "1,00", "1,00", code="K1"), quantity=None, line_total=None)
    b = replace(line(2, "1", "1,00", "1,00", code="K1"), quantity=None, line_total=None)
    assert not dup(a, b)


def test_row_number_codes_and_sublines_are_not_duplicates() -> None:
    a = line(1, "1", "1,00", "1,00", code="1", flags=("code_is_row_number",))
    b = line(2, "1", "1,00", "1,00", code="1", flags=("code_is_row_number",))
    s1 = line(3, "1", "1,00", "1,00", code="7", flags=("resource_subline",))
    s2 = line(4, "1", "1,00", "1,00", code="7", flags=("resource_subline",))
    assert not dup(a, b, s1, s2)


def test_distinct_duplicate_groups_with_one_code_get_distinct_subject_keys() -> None:
    lines = [
        line(1, "1", "1,00", "1,00", code="K", desc="А"),
        line(2, "1", "1,00", "1,00", code="K", desc="А"),
        line(3, "1", "1,00", "1,00", code="K", desc="Б"),
        line(4, "1", "1,00", "1,00", code="K", desc="Б"),
    ]
    keys = {f.subject_key for f in dup(*lines)}
    assert len(keys) == 2


# ------------------------------------------------------------------ units


@pytest.mark.parametrize(
    ("raw", "unit"),
    [
        ("м3", "м3"),
        ("м³", "м3"),
        ("м2", "м2"),
        ("1 т", "т"),
        ("100 м2", "100 м2"),
        ("100м2", "100 м2"),
        ("1000 м3", "1000 м3"),
        ("10 шт.", "10 шт"),
        ("100 шт.", "100 шт"),
        ("1000 шт.", "1000 шт"),
        ("тыс. шт", "1000 шт"),
        ("100 м", "100 м"),
        ("1000 усл. шт.", "1000 усл.шт"),
        ("компл", "компл"),
        ("чел.-ч", "чел.-ч"),
        ("маш.-ч", "маш.-ч"),
        ("км", "км"),
        ("га", "га"),
        ("гектар", "га"),
        ("кг", "кг"),
        ("л", "л"),
        ("т·км", "т·км"),
        ("дана", "шт"),
        ("текше метр", "м3"),
        ("шаршы метр", "м2"),
        ("жиынтық", "компл"),
        ("адам-сағ", "чел.-ч"),
        ("м3 грунта", "м3"),
        ("м² покрытия", "м2"),
        ("шт. сборных", "шт"),
        ("чел. чел.-ч", "чел.-ч"),
        ("Работы по чел.-ч", "чел.-ч"),
    ],
)
def test_real_ru_kk_construction_units(raw: str, unit: str) -> None:
    assert normalize_unit(raw) == unit


@pytest.mark.parametrize(
    "raw",
    [
        "тенге",
        "Тенге",
        "т енге",
        "м3, маш.-ч",
        "3 кг",
        "7 м2",
        "опоры",  # a case form of a count unit is not guessed ("опора" is read, flagged)
        "колодца",
        "",
        "%  кг",
        "и",
    ],
)
def test_non_units_and_ambiguous_cells_stay_unknown(raw: str) -> None:
    assert normalize_unit(raw) is None


def test_validation_reads_units_of_lines_stored_before_the_normalizer_grew() -> None:
    old = replace(line(1, "1", "1,00", "1,00"), unit_raw="100 м2", unit_normalized=None)
    assert not by_rule(rules.boq_findings(boq(old), CFG), "boq.unknown_unit.v1")
    unknown = replace(old, unit_raw="грунта")
    assert by_rule(rules.boq_findings(boq(unknown), CFG), "boq.unknown_unit.v1")
