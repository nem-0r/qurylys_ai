"""BoQ table extraction: golden sidecars in both modes, numbers, units, edge cases."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from qurylys.document_processing import pdf
from qurylys.document_processing.tables import (
    MODE_BORDERLESS,
    MODE_RULED,
    extract_page_tables,
    extract_tables,
    normalize_unit,
    parse_number,
)
from qurylys.document_processing.tables.extract import _borderless_table, page_words
from qurylys.document_processing.tables.vocab import classify_label, header_role
from qurylys.extraction.rules.boq import BoqLineRecord, build_boq_lines

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"
BOQ_FIXTURES = [
    "boq_ru_grid",
    "boq_kk_grid",
    "boq_ru_borderless",
    "boq_ru_arith_error",
    "boq_kk_split_rows",
]


def lines_of(name: str) -> list[BoqLineRecord]:
    return build_boq_lines(extract_tables(SYN / f"{name}.pdf").tables)


def golden(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SYN / f"{name}.json").read_text(encoding="utf-8"))
    return data


def assert_matches_golden(lines: list[BoqLineRecord], gold: dict[str, Any]) -> None:
    items = [ln for ln in lines if ln.row_kind == "item"]
    assert len(items) == len(gold["expected_items"])
    for got, want in zip(items, gold["expected_items"], strict=True):
        assert got.item_code == want["item_code"]
        assert got.description == want["description"]
        assert got.unit_raw == want["unit_raw"]
        assert got.unit_normalized == want["unit_normalized"]
        assert got.quantity == Decimal(want["quantity"])
        assert got.unit_price == Decimal(want["unit_price"])
        assert got.line_total == Decimal(want["line_total"])
        assert got.section == want["section"]
    totals = [ln for ln in lines if ln.row_kind not in ("item", "section")]
    assert [(t.row_kind, t.line_total) for t in totals] == [
        (t["row_kind"], Decimal(t["line_total"])) for t in gold["expected_totals"]
    ]


@pytest.mark.parametrize("name", BOQ_FIXTURES)
def test_fixture_matches_golden(name: str) -> None:
    gold = golden(name)
    result = extract_tables(SYN / f"{name}.pdf")
    assert result.errors == []
    assert [t.mode for t in result.tables] == [
        MODE_RULED if gold["table_mode"] == "ruled" else MODE_BORDERLESS
    ]
    assert_matches_golden(build_boq_lines(result.tables), gold)


@pytest.mark.parametrize("name", BOQ_FIXTURES)
def test_every_value_cell_keeps_a_bbox_inside_the_page(name: str) -> None:
    lines = lines_of(name)
    assert lines
    for ln in lines:
        x0, y0, x1, y1 = ln.row_bbox
        assert 0 <= x0 < x1 <= 595 and 0 <= y0 < y1 <= 842
        if ln.row_kind == "item":
            for role in ("description", "quantity", "unit_price", "line_total"):
                cell = ln.cells[role]
                assert cell.bbox is not None, (ln.row_index, role)
                assert cell.bbox[0] < cell.bbox[2]


def test_raw_text_and_decimal_are_kept_separately() -> None:
    item = next(ln for ln in lines_of("boq_ru_grid") if ln.item_code == "2")
    assert item.unit_raw == "куб.м" and item.unit_normalized == "м3"
    assert item.quantity_raw == "40,5" and item.quantity == Decimal("40.5")
    assert item.line_total_raw == "405 000,00" and item.line_total == Decimal("405000.00")


def test_borderless_fallback_reads_a_ruled_table_identically() -> None:
    """The word-geometry fallback must reproduce the grid result on the same page."""
    with pdf.open_pdf(SYN / "boq_ru_grid.pdf") as doc:
        page = doc.load_page(0)
        table = _borderless_table(page_words(page), 1, None)
    assert table is not None and table.mode == MODE_BORDERLESS
    assert_matches_golden(build_boq_lines([table]), golden("boq_ru_grid"))


def test_ruled_extractor_is_not_used_for_borderless_page() -> None:
    with pdf.open_pdf(SYN / "boq_ru_borderless.pdf") as doc:
        tables = extract_page_tables(doc.load_page(0), 1)
    assert [t.mode for t in tables] == [MODE_BORDERLESS]


def test_split_rows_are_merged_and_flagged() -> None:
    items = {ln.item_code: ln for ln in lines_of("boq_kk_split_rows") if ln.row_kind == "item"}
    assert items["2"].description == "Бетон дайындығын орнату және тығыздау"
    assert "continuation_merged" in items["2"].flags
    assert "values_on_next_row" in items["3"].flags
    assert items["3"].quantity == Decimal(4) and items["3"].line_total == Decimal("600000.00")
    # the merged row's bbox spans both source rows
    one_row_height = items["1"].row_bbox[3] - items["1"].row_bbox[1]
    assert items["2"].row_bbox[3] - items["2"].row_bbox[1] > 1.5 * one_row_height


def test_row_indexes_are_dense_and_ordered() -> None:
    lines = lines_of("boq_kk_split_rows")
    assert [ln.row_index for ln in lines] == list(range(len(lines)))


def test_contract_pdf_has_no_boq_tables() -> None:
    assert extract_tables(SYN / "contract_ru.pdf").tables == []


def test_scanned_pdf_has_no_tables_and_no_error() -> None:
    result = extract_tables(SYN / "scan_ru.pdf")
    assert result.tables == [] and result.errors == []


def test_rotated_page_does_not_crash() -> None:
    """A page with /Rotate takes the word-geometry path; nothing may raise."""
    doc = pymupdf.open(SYN / "boq_ru_borderless.pdf")
    doc[0].set_rotation(90)
    tables = extract_page_tables(doc[0], 1)
    assert all(t.mode == MODE_BORDERLESS for t in tables)


# ------------------------------------------------------------------ numbers


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("1 234,50", "1234.50"),  # AC-05.6
        ("1 234,50", "1234.50"),
        ("1 000 000,00", "1000000.00"),
        ("1.234,50", "1234.50"),
        ("1,234.50", "1234.50"),
        ("40,5", "40.5"),
        ("500", "500"),
        ("1.250.000", "1250000"),
        ("-12,5", "-12.5"),
        ("(12,5)", "-12.5"),
        ("12 500,00 тг", "12500.00"),
    ],
)
def test_parse_number(raw: str, value: str) -> None:
    parsed = parse_number(raw)
    assert parsed.value == Decimal(value) and not parsed.empty


@pytest.mark.parametrize("raw", ["", "  ", "-", "—", None])
def test_empty_cells(raw: str | None) -> None:
    parsed = parse_number(raw)
    assert parsed.empty and parsed.value is None


@pytest.mark.parametrize("raw", ["abc", "12a", "1,2,3", "1.2.3", "1,234,5", "12,", ",5"])
def test_unparseable_numbers(raw: str) -> None:
    parsed = parse_number(raw)
    assert parsed.value is None and not parsed.empty


@pytest.mark.parametrize("raw", ["1.250", "2,500"])
def test_three_digit_tail_is_flagged_ambiguous(raw: str) -> None:
    parsed = parse_number(raw)
    assert parsed.ambiguous and parsed.value is not None


def test_no_float_in_parsed_values() -> None:
    assert type(parse_number("0,1").value) is Decimal
    assert parse_number("0,1").value + parse_number("0,2").value == Decimal("0.3")


# ------------------------------------------------------------------ units / vocabulary


@pytest.mark.parametrize(
    ("raw", "unit"),
    [
        ("м3", "м3"), ("м³", "м3"), ("М3", "м3"), ("куб.м", "м3"), ("куб. м", "м3"),
        ("текше метр", "м3"), ("м2", "м2"), ("м²", "м2"), ("кв.м", "м2"), ("шаршы метр", "м2"),
        ("т", "т"), ("тонна", "т"), ("шт", "шт"), ("шт.", "шт"), ("кг", "кг"), ("п.м", "м"),
        ("компл.", "компл"),
    ],
)  # fmt: skip
def test_normalize_unit(raw: str, unit: str) -> None:
    assert normalize_unit(raw) == unit


@pytest.mark.parametrize("raw", ["", "  ", None, "бочка", "xyz"])
def test_unknown_unit_is_none(raw: str | None) -> None:
    assert normalize_unit(raw) is None


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("№", "row_no"), ("№ п/п", "row_no"), ("Код", "code"),
        ("Наименование работ", "description"), ("Атауы", "description"),
        ("Жұмыс атауы", "description"),
        ("Ед.изм.", "unit"), ("Ед. изм", "unit"), ("Өлш.бір.", "unit"),
        ("Кол-во", "quantity"), ("Количество", "quantity"), ("Саны", "quantity"),
        ("Цена, тг", "unit_price"), ("Бағасы", "unit_price"),
        ("Сумма", "line_total"), ("Сомасы, тг", "line_total"),
    ],
)  # fmt: skip
def test_header_vocabulary(text: str, role: str) -> None:
    assert header_role(text) == role


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("Итого", "total"), ("Всего", "total"), ("Жиыны", "total"),
        ("Итого без НДС", "total"),
        ("НДС 12%", "vat"), ("ҚҚС 16%", "vat"),
        ("Всего с НДС", "total_with_vat"), ("ҚҚС-пен барлығы", "total_with_vat"),
        ("Итого по разделу 1", "subtotal"),
        ("Разработка грунта", None),
    ],
)  # fmt: skip
def test_classify_label(label: str, kind: str | None) -> None:
    assert classify_label(label) == kind
