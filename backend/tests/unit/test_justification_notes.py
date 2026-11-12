"""Justification-column notes and code-column numbering in local estimates (АВС-style).

Real failure (public KZ estimates, reprocess 9): ~12 000 lines below items such as
"РСНБ РК 2022", "Кзтр и Кэм=1,12", "и доп. вып. 28", "из них:" or the software footer were
read as section titles; items then carried a junk section and legitimate repeats of a norm
across local estimates were reported as duplicate positions. Items numbered in the code column
("49") with a breakdown "49.1", "49.1.1" added the breakdown to sums a second time.
Synthetic rows reproduce the printed shapes.
"""

from __future__ import annotations

from decimal import Decimal as D

import pytest
from test_cost_components import HEADER, ROLES, _lines

from qurylys.document_processing.tables.extract import Cell, ExtractedTable, TableRow
from qurylys.extraction.rules.boq import NOTE_FLAG, build_boq_lines, is_justification_note


@pytest.mark.parametrize(
    "text",
    [
        "РСНБ РК 2022",
        "ЕСЦ РСНБ РК 2024",
        "ЭСН РК 8.04-01-2024 Кзтр и",
        "Кзтр и Кэм=1,12",
        "Кмат=0,963",
        "1, Кзтр=1,15, Кэм=1,25",
        "и доп. вып. 32",
        "НДЦС РК 8.04-07-2024, п. 3.7,",
        "из них:",
        "Состав работ:",
        "Программный комплекс АВС (редакция 2026.1) 1000050",
        "Страниц - 117",
    ],
)
def test_justification_notes_are_recognised(text: str) -> None:
    assert is_justification_note(text, code_cell=True)


@pytest.mark.parametrize(
    "text", ["Раздел 1. Земляные работы", "1-бөлім. Жер жұмыстары", "Кабель", "D=110 мм", ""]
)
def test_section_titles_and_item_text_are_not_notes(text: str) -> None:
    assert not is_justification_note(text)


def test_coefficients_count_as_notes_only_in_the_code_cell() -> None:
    assert is_justification_note("=0,3", code_cell=True)
    assert is_justification_note("К=2", code_cell=True)
    assert not is_justification_note("D=110 мм")


def test_note_rows_never_become_sections_and_keep_the_real_section() -> None:
    got = _lines(
        [
            ["", "Раздел 1. Земляные работы", "", "", "", ""],
            ["01-01-003", "Разработка грунта", "м3", "10", "100", "1000"],
            ["РСНБ РК 2022", "", "", "", "", ""],
            ["Кзтр и Кэм=1,12", "", "", "", "", ""],
            ["", "Программный комплекс АВС (редакция 2026.1) 1000050", "", "", "", ""],
            ["01-01-003", "Разработка грунта", "м3", "5", "100", "500"],
        ]
    )
    sections = [g.description for g in got if g.row_kind == "section"]
    assert sections == ["Раздел 1. Земляные работы"]
    items = [g for g in got if g.row_kind == "item"]
    assert [g.section for g in items] == ["Раздел 1. Земляные работы"] * 2
    assert [g.line_total for g in items] == [D("1000"), D("500")]


def test_note_in_the_code_cell_with_a_description_continues_the_item() -> None:
    got = _lines(
        [
            ["01-01-003", "Разработка грунта в отвал", "м3", "10", "100", "1000"],
            ["РСНБ РК 2022", "экскаваторами емкостью ковша 0,5 м3", "", "", "", ""],
        ]
    )
    (item,) = [g for g in got if g.row_kind == "item"]
    assert item.description == "Разработка грунта в отвал экскаваторами емкостью ковша 0,5 м3"
    assert item.item_code == "01-01-003"


def test_note_between_an_item_head_and_its_values_does_not_break_the_item() -> None:
    got = _lines(
        [
            ["01-01-003", "Разработка грунта", "", "", "", ""],
            ["ЕСЦ", "", "", "", "", ""],
            ["", "", "м3", "10", "100", "1000"],
        ]
    )
    items = [g for g in got if g.row_kind == "item"]
    assert [(g.item_code, g.line_total) for g in items] == [("01-01-003", D("1000"))]


def test_code_column_breakdown_is_flagged_as_subline() -> None:
    got = _lines(
        [
            ["49", "Засыпка вручную траншей", "м3", "6 500,197", "3 708", "24 102 730"],
            ["49.1", "затраты на труд рабочих", "", "", "3 708", "24 102 730"],
            ["49.1.1", "Затраты труда рабочих", "чел.-ч", "6 442,995", "3 741", "24 103 245"],
            ["50", "Засыпка траншей", "м3", "10", "100", "1000"],
            ["50.1", "Песок", "м3", "1", "100", "100"],
        ]
    )
    by_code = {g.item_code: g for g in got if g.row_kind == "item"}
    assert "resource_subline" in by_code["49.1.1"].flags
    assert "resource_subline" in by_code["49.1"].flags
    assert "resource_subline" not in by_code["49"].flags
    assert "resource_subline" not in by_code["50"].flags
    assert "resource_subline" in by_code["50.1"].flags


def test_dotted_numbers_without_a_priced_parent_stay_items() -> None:
    got = _lines(
        [
            ["1", "Земляные работы", "", "", "", ""],
            ["1.1", "Разработка грунта", "м3", "10", "100", "1000"],
            ["1.2", "Обратная засыпка", "м3", "5", "50", "250"],
        ]
    )
    items = [g for g in got if g.row_kind == "item" and g.item_code in ("1.1", "1.2")]
    assert len(items) == 2
    assert not any("resource_subline" in g.flags for g in items)


def test_note_flag_name_is_stable() -> None:
    assert NOTE_FLAG == "justification_note"


# ------------------------------------------------------------------ footers, section totals,
# labour norms (real shapes: 311 footer rows / 13 docs, 181 section totals / 27 docs, 534
# labour-norm rows / 45 docs in reprocess 9)


def test_software_footer_with_numbers_is_never_a_line() -> None:
    got = _lines(
        [
            ["01-01-003", "Разработка грунта", "м3", "10", "100", "1000"],
            ["Программный", "(редакция 2024.11) 14", "", "", "", "248780"],
            ["01-01-004", "Засыпка", "м3", "5", "100", "500"],
        ]
    )
    assert [g.item_code for g in got] == ["01-01-003", "01-01-004"]


def test_section_title_with_its_total_is_a_section_not_an_item() -> None:
    got = _lines(
        [
            ["01-01-003", "Разработка грунта", "м3", "10", "100", "1000"],
            ["", "Раздел 2. Кровля из них:", "", "", "", "18261187"],
            ["", "1-бөлім. Жер жұмыстары", "", "", "", "552 951"],
        ]
    )
    kinds = [(g.row_kind, g.line_total) for g in got]
    assert kinds == [("item", D("1000")), ("section", D("18261187")), ("section", D("552951"))]
    assert all("section_total" in g.flags for g in got if g.row_kind == "section")


def test_priced_row_that_is_not_a_section_title_stays_an_item() -> None:
    got = _lines([["", "Разработка грунта вручную", "", "", "", "1000"]])
    assert [g.row_kind for g in got] == ["item"]


def test_labour_norm_line_is_a_breakdown_not_a_priced_item() -> None:
    got = _lines(
        [
            ["01-01-003", "Разработка грунта", "м3", "10", "100", "1000"],
            ["", "нормативная трудоемкость", "чел.-ч", "5", "", ""],
            ["", "Затраты труда рабочих", "чел.-ч", "5", "200", "1000"],
        ]
    )
    norm = next(g for g in got if g.description == "нормативная трудоемкость")
    assert {"labour_norm", "resource_subline"} <= set(norm.flags)
    paid = next(g for g in got if g.description == "Затраты труда рабочих")
    assert "labour_norm" not in paid.flags


# ------------------------------------------------------------------ volume formulas and price
# bases under an item (real shapes, reprocess 20: "Формула объема = ..." ~1 700 item rows under
# a junk section in 3 docs, "СпрСЦ | 04.2025" ~2 500 in 5 docs, "8.04-08-2024 табл.7" in 4 docs)


@pytest.mark.parametrize(
    "text",
    [
        "Формула объема = 7,2*0,01",
        "Формула объёма = 20+40+30+30",
        "36*0,18+36*0,1+12*0,08+13*0,16",
        "СпрСЦ 04.2025",
        "ПрСЦ 07.2026 № 1-3",
        "Прайс.",
        "8.04-08-2024 табл.7",
        "РК.8.03-04-2024г. 1601-0203-01 п.2",
        "ТЧ 09 табл.3 п.3.5 Кзтр=0,6,",
    ],
)
def test_volume_formulas_and_price_bases_are_notes(text: str) -> None:
    assert is_justification_note(text)


@pytest.mark.parametrize("text", ["25*2", "57х3,5", "100", "2. Присоединение", "Трубы 25*2"])
def test_sizes_and_numbered_titles_are_not_formula_notes(text: str) -> None:
    assert not is_justification_note(text)


def test_price_basis_starting_in_the_number_column_is_not_a_section() -> None:
    roles = {0: "row_no", **{k + 1: v for k, v in ROLES.items()}}
    header = {0: "№ п/п", **{k + 1: v for k, v in HEADER.items()}}
    rows = [
        ["", "", "Раздел 1. Пожарная сигнализация", "", "", "", ""],
        ["3", "248-306-0373", "Аккумулятор 12 В, 4,5 А/ч", "шт.", "1", "15 541", "15 541"],
        ["СпрСЦ", "", "04.2025", "", "", "", ""],
        ["", "", "Формула объема =", "", "", "", ""],
        ["", "", "36*0,18+36*0,1+12*0,08", "", "", "", ""],
        ["4", "6125-0601-0202", "Монтаж извещателя", "шт.", "16", "12 537", "200 592"],
    ]
    trs = [TableRow(1, tuple(Cell(t, None) for t in r), (0.0, 0.0, 1.0, 1.0)) for r in rows]
    table = ExtractedTable(
        1, "borderless", roles, trs, None, (0.0, 0.0, 1.0, 1.0), None, "item", 1.0, header
    )
    got = build_boq_lines([table])
    assert [g.description for g in got if g.row_kind == "section"] == [
        "Раздел 1. Пожарная сигнализация"
    ]
    items = [g for g in got if g.row_kind == "item"]
    assert [g.item_code for g in items] == ["248-306-0373", "6125-0601-0202"]
    assert {g.section for g in items} == {"Раздел 1. Пожарная сигнализация"}
