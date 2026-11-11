"""Cost-structure rows of local estimates and currency words in the unit column.

Synthetic tables only. Rows without unit and quantity but with a price and a total whose
description is a cost-structure label are flagged ``cost_component`` (overheads / profit also
``cost_additive``); a currency word in the unit cell is flagged ``unit_column_suspect``.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from qurylys.document_processing.tables.extract import Cell, ExtractedTable, TableRow
from qurylys.extraction.rules.boq import (
    BoqLineRecord,
    build_boq_lines,
    cost_component_flags,
    is_currency_unit,
)
from qurylys.validation import rules
from qurylys.validation.config import ValidationConfig
from qurylys.validation.model import BoqDoc, LineIn

D = Decimal
CFG = ValidationConfig()
ROLES = {0: "code", 1: "description", 2: "unit", 3: "quantity", 4: "unit_price", 5: "line_total"}
HEADER = {
    0: "Шифр",
    1: "Наименование работ и затрат",
    2: "Единица измерения",
    3: "Количество",
    4: "Стоимость единицы, тенге",
    5: "Общая стоимость, тенге",
}


def _table(rows: list[list[str]]) -> ExtractedTable:
    trs = [TableRow(1, tuple(Cell(t, None) for t in r), (0.0, 0.0, 1.0, 1.0)) for r in rows]
    return ExtractedTable(
        1, "borderless", dict(ROLES), trs, None, (0.0, 0.0, 1.0, 1.0), None, "item", 1.0, HEADER
    )


def _lines(rows: list[list[str]]) -> list[BoqLineRecord]:
    return build_boq_lines([_table(rows)])


@pytest.mark.parametrize(
    "label",
    [
        "Накладные расходы",
        "Сметная прибыль",
        "ФОТ",
        "Итого прямые затраты",
        "в т.ч. зарплата",
        "в том числе оплата труда рабочих",
        "в т ом числе оплата труда",
        "Эксплуатация машин",
        "Машины и механизмы",
        "Материалы",
        "Материалы, изделия и конструкции",
        "Затраты на труд рабочих",
        "Всего по позиции",
        "НДС 16%",
        "Үстеме шығыстар",
        "Сметалық пайда",
        "Оның ішінде жалақы",
        "Еңбекақы",
    ],
)
def test_cost_vocabulary_is_flagged(label: str) -> None:
    assert "cost_component" in cost_component_flags(label)


@pytest.mark.parametrize(
    "label",
    [
        "Устройство фундаментов",
        "Материальная ведомость",  # not the bare word "материалы"
        "Материалы для устройства кровли",
        "Монтаж машинного отделения",
        "Оборудование",  # only a cost line when the unit cell is a currency word
        "",
    ],
)
def test_ordinary_work_labels_are_not_flagged(label: str) -> None:
    assert cost_component_flags(label) == ()


def test_overheads_and_profit_are_additive_the_rest_is_not() -> None:
    assert "cost_additive" in cost_component_flags("Накладные расходы 12%")
    assert "cost_additive" in cost_component_flags("Сметная прибыль")
    assert "cost_additive" in cost_component_flags("Үстеме шығыстар")
    assert "cost_additive" not in cost_component_flags("Эксплуатация машин")
    assert "cost_additive" not in cost_component_flags("в том числе оплата труда")


def test_money_line_labels_need_a_currency_unit() -> None:
    assert cost_component_flags("Оборудование", money_unit=True) == ("cost_component",)


@pytest.mark.parametrize("unit", ["Тенге", "тенге", "т енге", "в тенге", "тг.", "теңге"])
def test_currency_words_are_recognised(unit: str) -> None:
    assert is_currency_unit(unit)


@pytest.mark.parametrize("unit", ["м3", "трубопровода", "", None, "тонна", "рубероид"])
def test_other_units_are_not_currency(unit: str | None) -> None:
    assert not is_currency_unit(unit)


def test_extraction_flags_cost_rows_but_not_work_items() -> None:
    got = _lines(
        [
            ["01-01", "Устройство фундаментов", "м3", "10", "1 000", "10 000"],
            ["", "Накладные расходы", "", "", "12", "1 200"],
            ["", "в т.ч. зарплата", "", "", "5", "500"],
            ["02-01", "Монтаж балок", "т", "2", "5 000", "10 000"],
        ]
    )
    flagged = [ln.description for ln in got if "cost_component" in ln.flags]
    assert flagged == ["Накладные расходы", "в т.ч. зарплата"]
    assert all(ln.row_kind == "item" for ln in got)  # kinds are untouched
    additive = [ln.description for ln in got if "cost_additive" in ln.flags]
    assert additive == ["Накладные расходы"]
    work = [ln for ln in got if "cost_component" not in ln.flags]
    assert [ln.unit_normalized for ln in work] == ["м3", "т"]


def test_a_row_with_a_unit_or_quantity_is_never_a_cost_component() -> None:
    got = _lines(
        [
            ["", "Материалы", "т", "", "10", "100"],
            ["", "Материалы", "", "5", "10", "50"],
        ]
    )
    assert len(got) == 2
    assert not any("cost_component" in ln.flags for ln in got)


def test_currency_unit_is_flagged_and_money_line_becomes_cost_component() -> None:
    got = _lines(
        [
            ["", "Сметная заработная плата", "Тенге", "", "", "337 906"],
            ["", "Оборудование", "Тенге", "", "", "1 000"],
            ["", "Бетонные работы", "т енге", "", "", "2 000"],
        ]
    )
    assert [("unit_column_suspect" in ln.flags, "cost_component" in ln.flags) for ln in got] == [
        (True, True),
        (True, True),
        (True, False),
    ]
    assert got[0].unit_raw == "Тенге"  # the raw cell is kept as read


# ------------------------------------------------------------------ validation


def _doc(recs: list[BoqLineRecord]) -> BoqDoc:
    lines = tuple(
        LineIn(
            i, r.row_kind, 1, r.item_code, r.description, r.unit_raw, r.unit_normalized,
            r.quantity, r.unit_price, r.line_total, r.quantity_raw, r.unit_price_raw,
            r.line_total_raw, r.section, r.flags, (0.0, 0.0, 1.0, 1.0), {}, uuid.uuid4(),
        )
        for i, r in enumerate(recs)
    )  # fmt: skip
    return BoqDoc(uuid.UUID(int=7), "est.pdf", lines)


def _ids(recs: list[BoqLineRecord]) -> list[str]:
    return [d.rule_id for d in rules.boq_findings(_doc(recs), CFG)]


def test_cost_rows_raise_no_missing_value_unknown_unit_or_arithmetic_findings() -> None:
    recs = _lines(
        [
            ["01-01", "Устройство фундаментов", "м3", "10", "1 000", "10 000"],
            ["", "Накладные расходы", "", "", "12", "999"],  # price x ? is meaningless here
            ["", "Сметная заработная плата", "Тенге", "", "", "337 906"],
            ["", "Оборудование", "Тенге", "", "", "5"],
        ]
    )
    ids = _ids(recs)
    assert "boq.missing_value.v1" not in ids
    assert "boq.unknown_unit.v1" not in ids
    assert "boq.line_arithmetic.v1" not in ids


def test_real_missing_values_are_still_reported() -> None:
    recs = _lines([["01-01", "Устройство фундаментов", "", "", "1 000", "10 000"]])
    assert "boq.missing_value.v1" in _ids(recs)


def test_unknown_units_that_are_not_currency_are_still_reported() -> None:
    recs = _lines([["01-01", "Устройство фундаментов", "конструкций", "10", "1 000", "10 000"]])
    assert "boq.unknown_unit.v1" in _ids(recs)


def _total(value: str) -> list[str]:
    return ["", "Итого", "", "", "", value]


def test_breakdown_rows_do_not_double_count_in_the_item_sum() -> None:
    recs = _lines(
        [
            ["01-01", "Устройство фундаментов", "м3", "10", "1 000", "10 000"],
            ["", "Затраты на труд рабочих", "", "", "5", "4 000"],
            ["", "в т.ч. оплата труда", "", "", "5", "2 000"],
            _total("10 000"),
        ]
    )
    ids = _ids(recs)
    assert "boq.sum_total.v1" not in ids and "boq.subtotal.v1" not in ids


def test_overheads_and_profit_stay_in_the_sum_that_includes_them() -> None:
    rows = [
        ["01-01", "Устройство фундаментов", "м3", "10", "1 000", "10 000"],
        ["", "Накладные расходы", "", "", "12", "1 200"],
        ["", "Сметная прибыль", "", "", "8", "800"],
    ]
    ok = _ids(_lines([*rows, _total("12 000")]))
    assert "boq.sum_total.v1" not in ok
    bad = _ids(_lines([*rows, _total("10 000")]))  # the overheads must be counted, so this fails
    assert "boq.sum_total.v1" in bad


@pytest.mark.parametrize(
    "label",
    [
        "в т.ч. затраты труда машинистов, экипаж 2 чел.",
        "в т .ч. зат рат ы т руда машинист ов, экипаж 2 чел.",  # split text layer
        "в т. ч. затраты труда машинистов",
        "В том числе затраты труда",
        "из них материалы заказчика",
        "оның ішінде машинистердің еңбек шығыны",
        "соның ішінде жалақы",
    ],
)
def test_of_which_rows_with_unit_and_quantity_are_breakdown(label: str) -> None:
    """Machinist labour in чел.-ч under a machine line: own unit + quantity, still a breakdown
    of the parent cost. It must not be summed (double count) nor arithmetic-checked (the total is
    quantity / crew x machine-hour price)."""
    got = _lines(
        [
            ["01-01", "Автокраны 10 т", "маш.-ч", "0,25984", "6 444", "1 674"],
            ["", label, "чел.-ч", "0,51968", "6 444", "1 674"],
        ]
    )
    assert "cost_component" not in got[0].flags
    assert "cost_component" in got[1].flags and "of_which" in got[1].flags
    assert "cost_additive" not in got[1].flags


@pytest.mark.parametrize(
    "label",
    ["Вывоз грунта", "Материалы", "Втулка стальная", "Изготовление и монтаж"],
)
def test_work_items_with_quantity_are_not_of_which(label: str) -> None:
    (ln,) = _lines([["01-02", label, "т", "2", "5 000", "10 000"]])
    assert "cost_component" not in ln.flags


def test_of_which_breakdown_raises_no_arithmetic_error_and_is_not_summed() -> None:
    recs = _lines(
        [
            ["01-01", "Автокраны 10 т", "маш.-ч", "0,25984", "6 444", "1 674"],
            ["", "в т.ч. затраты труда машинистов, экипаж 2 чел.", "чел.-ч", "0,51968", "6 444",
             "1 674"],
            _total("1 674"),
        ]
    )  # fmt: skip
    ids = _ids(recs)
    assert "boq.line_arithmetic.v1" not in ids
    assert "boq.sum_total.v1" not in ids and "boq.subtotal.v1" not in ids


def test_name_line_after_of_which_row_heads_the_next_item() -> None:
    """Real ABC-RK layout: a machine name wraps above its values row. The text-only line after
    an "of which" row belongs to the NEXT machine, not to the breakdown row."""
    got = _lines(
        [
            ["321-212-0301", "Трактор с щетками дорожными навесными", "маш.-ч", "0,87696",
             "10 682", "9 368"],
            ["", "в т.ч. затраты труда машинистов, экипаж 1", "чел.-ч", "0,87696", "3 412",
             "2 992"],
            ["", "Автомобили-самосвалы общестроительные (дорожные)", "", "", "", ""],
            ["332-101-0103", "грузоподъёмностью 15 т", "маш.-ч", "1,1592", "12 105", "14 032"],
        ]
    )  # fmt: skip
    assert [ln.description for ln in got] == [
        "Трактор с щетками дорожными навесными",
        "в т.ч. затраты труда машинистов, экипаж 1",
        "Автомобили-самосвалы общестроительные (дорожные) грузоподъёмностью 15 т",
    ]
    assert "head_line_merged" in got[2].flags and got[2].item_code == "332-101-0103"
    assert "continuation_merged" not in got[1].flags


def test_of_which_tail_and_two_line_head() -> None:
    got = _lines(
        [
            ["01-01", "Автокраны", "маш.-ч", "1", "100", "100"],
            ["", "в т.ч. затраты труда машинистов,", "чел.-ч", "2", "10", "10"],
            ["", "экипаж 2 чел.", "", "", "", ""],
            ["", "Автомобили бортовые", "", "", "", ""],
            ["", "грузопассажирские", "", "", "", ""],
            ["01-02", "грузоподъёмностью до 5 т", "маш.-ч", "2", "50", "100"],
        ]
    )
    assert [ln.description for ln in got] == [
        "Автокраны",
        "в т.ч. затраты труда машинистов, экипаж 2 чел.",
        "Автомобили бортовые грузопассажирские грузоподъёмностью до 5 т",
    ]


def test_held_head_without_a_following_item_falls_back_to_continuation() -> None:
    got = _lines(
        [
            ["01-01", "Автокраны", "маш.-ч", "1", "100", "100"],
            ["", "в т.ч. затраты труда машинистов", "чел.-ч", "1", "10", "10"],
            ["", "примечание к расчёту", "", "", "", ""],
        ]
    )
    assert got[-1].description == "в т.ч. затраты труда машинистов примечание к расчёту"
    assert "continuation_merged" in got[-1].flags
