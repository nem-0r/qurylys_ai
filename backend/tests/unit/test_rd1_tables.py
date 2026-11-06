"""RD1: column mapping / schema gating / numeric safety on synthetic real-layout patterns."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from qurylys.document_processing.tables import extract_tables
from qurylys.document_processing.tables.extract import TABLE_PAGES_ENV, table_page_cap
from qurylys.document_processing.tables.vocab import header_kind, header_role
from qurylys.extraction.rules.boq import BoqLineRecord, build_boq_lines

RP = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / "real_patterns"


def lines_of(name: str) -> list[BoqLineRecord]:
    return build_boq_lines(extract_tables(RP / name).tables)


def items(name: str) -> list[BoqLineRecord]:
    return [ln for ln in lines_of(name) if ln.row_kind == "item"]


def test_multiline_header_maps_code_and_row_number_separately() -> None:
    result = extract_tables(RP / "rp_multiline_header_item.pdf")
    assert [t.schema for t in result.tables] == ["item", "item"]  # page 2 continues the table
    t = result.tables[0]
    assert set(t.roles.values()) == {
        "row_no", "code", "description", "unit", "quantity", "unit_price", "line_total",
    }  # fmt: skip
    assert t.confidence == 1.0
    assert t.header_texts[5] == "Стоимость единицы, тенге"
    got = items("rp_multiline_header_item.pdf")
    assert [i.item_code for i in got] == ["АБ-01-001", "АБ-01-002", None, "АБ-02-001", "АБ-02-002"]
    assert "missing_code" in got[2].flags
    assert (got[0].quantity, got[0].unit_price, got[0].line_total) == (
        Decimal("1250.5"), Decimal("2000.00"), Decimal("2501000.00"),
    )  # fmt: skip
    assert all(
        i.quantity * i.unit_price == i.line_total
        for i in got
        if i.quantity and i.unit_price and i.line_total
    )  # type: ignore[operator]
    totals = [ln for ln in lines_of("rp_multiline_header_item.pdf") if ln.row_kind == "total"]
    assert [t.line_total for t in totals] == [Decimal("2541520.00")]


def test_group_header_spans_both_price_columns() -> None:
    t = extract_tables(RP / "rp_group_header_estimate.pdf").tables[0]
    assert t.roles == {
        0: "row_no", 1: "description", 2: "unit", 3: "quantity", 4: "unit_price", 5: "line_total",
    }  # fmt: skip
    got = items("rp_group_header_estimate.pdf")
    assert [(i.quantity, i.unit_price, i.line_total) for i in got] == [
        (Decimal(45), Decimal("1500.00"), Decimal("67500.00")),
        (Decimal("120.5"), Decimal("800.00"), Decimal("96400.00")),
        (Decimal(8), Decimal("12000.00"), Decimal("96000.00")),
    ]
    # no printed code column: the row number stands in and says so
    assert [i.item_code for i in got] == ["1", "2", "3"]
    assert all("code_is_row_number" in i.flags for i in got)


def test_ruled_two_row_header_with_merged_group_cell() -> None:
    result = extract_tables(RP / "rp_ruled_two_row_header.pdf")
    assert [t.mode for t in result.tables] == ["ruled"]
    assert result.tables[0].roles[5] == "unit_price" and result.tables[0].roles[6] == "line_total"
    got = items("rp_ruled_two_row_header.pdf")
    assert [i.item_code for i in got] == ["РР-1", "РР-2"]
    assert got[0].line_total == Decimal("10500.00")


@pytest.mark.parametrize(
    ("name", "schema"),
    [
        ("rp_resource_table.pdf", "resource"),
        ("rp_prose_table.pdf", "unrelated"),
    ],
)
def test_non_item_tables_are_classified_and_yield_no_lines(name: str, schema: str) -> None:
    result = extract_tables(RP / name)
    assert [t.schema for t in result.tables] == [schema]
    assert build_boq_lines(result.tables) == []


def test_summary_table_yields_summary_rows_never_items() -> None:
    result = extract_tables(RP / "rp_summary_table.pdf")
    assert [t.schema for t in result.tables] == ["summary"]
    got = build_boq_lines(result.tables)
    assert [ln.row_kind for ln in got] == ["subtotal", "subtotal", "subtotal", "total"]
    assert [ln.line_total for ln in got] == [
        Decimal("1200.5"), Decimal("55000.0"), Decimal("2000.0"), Decimal("58200.5"),
    ]  # fmt: skip
    assert all(ln.quantity is None and ln.unit_price is None for ln in got)
    assert all("table_schema:summary" in ln.flags for ln in got)
    assert all("cost_unit:thousand" in ln.flags for ln in got)  # "тыс. тенге" in the header


def test_item_lines_carry_schema_and_confidence_flags() -> None:
    first = lines_of("rp_multiline_header_item.pdf")[0]
    assert "table_schema:item" in first.flags and "column_confidence:1.00" in first.flags


def test_numeric_edge_cells_are_rejected_not_clamped() -> None:
    got = {i.item_code: i for i in items("rp_numeric_edge.pdf")}
    assert len(got) == 6
    big = got["ЗЗ-2"]
    assert big.quantity is None and big.quantity_raw == "123 456 789 012 345"
    assert "numeric_out_of_range" in big.flags and "unparseable:quantity" in big.flags
    huge = got["ЗЗ-4"]
    assert huge.line_total is None and huge.line_total_raw == "123 456 789 012 345 678 901"
    assert huge.quantity == Decimal(2)  # the other cells of the row survive
    merged = got["ЗЗ-3"]
    assert merged.quantity is None and merged.quantity_raw == "10 20"
    assert "multi_value_cell" in merged.flags
    rounded = got["ЗЗ-5"]
    assert rounded.quantity == Decimal("0.1234567")
    assert rounded.quantity_raw == "0,1234567" and "numeric_scale_rounded:quantity" in rounded.flags
    assert got["ЗЗ-6"].line_total == Decimal("12.00") and got["ЗЗ-1"].quantity == Decimal("1250.5")


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("Кол-во", "quantity"), ("Количество", "quantity"), ("Объем работ", "quantity"),
        ("Ед. изм.", "unit"), ("Единица измерения", "unit"), ("Өлшем бірлігі", "unit"),
        ("Цена за ед.", "unit_price"), ("Стоимость единицы, тенге", "unit_price"),
        ("Стоимость, тенге на единицу", "unit_price"), ("Стоимость единицы всего", "unit_price"),
        ("Сметная стоимость", "line_total"), ("Всего", "line_total"),
        ("Общая стоимость, тенге", "line_total"), ("Стоимость, тенге всего", "line_total"),
        ("Сумма затрат", "line_total"), ("Жалпы құны, теңге", "line_total"),
        ("Шифр/Обоснование", "code"), ("Шифр норматива", "code"), ("Код ресурса", "code"),
        ("Номер по порядку", "row_no"), ("№ п/п", "row_no"), ("Реттік №", "row_no"),
        ("Наименование работ и затрат", "description"), ("Атауы", "description"),
    ],
)  # fmt: skip
def test_header_vocab_real_layouts(text: str, role: str) -> None:
    assert header_role(text) == role


def test_header_kind() -> None:
    assert header_kind(["Наименование работ", "Единица", "Количество", "Цена"]) == "item"
    assert header_kind(["Наименование ресурсов", "Количество", "Цена"]) == "resource"
    assert header_kind(["Наименование глав", "Сметная стоимость"]) == "summary"
    assert header_kind(["Наименование", "Ед.", "Количество"]) == "quantity_statement"


def test_table_page_cap_is_configurable_and_visible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pymupdf

    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    for _ in range(7):
        doc.new_page(width=595, height=842)
    pdf = tmp_path / "seven.pdf"
    doc.save(pdf)
    monkeypatch.setenv(TABLE_PAGES_ENV, "5")
    assert table_page_cap() == 5
    result = extract_tables(pdf)
    assert (result.pages_total, result.page_cap, result.pages_skipped) == (7, 5, 2)
    assert result.pages_scanned == 5
    assert any("table_page_cap" in e and "2 skipped" in e and "limit 5" in e for e in result.errors)
    monkeypatch.setenv(TABLE_PAGES_ENV, "9")
    assert extract_tables(pdf).errors == []


@pytest.mark.parametrize("raw", ["", "abc", "-3", "0"])
def test_bad_cap_values_fall_back_safely(raw: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(TABLE_PAGES_ENV, raw)
    assert 1 <= table_page_cap() <= 200


def test_cap_is_visible_in_the_tables_stage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pymupdf

    from qurylys.jobs.pymupdf_runner import extract_boq
    from qurylys.jobs.runner import PipelineOutput

    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    for _ in range(4):
        doc.new_page(width=595, height=842)
    pdf = tmp_path / "four.pdf"
    doc.save(pdf)
    monkeypatch.setenv(TABLE_PAGES_ENV, "3")
    out = extract_boq(pdf, PipelineOutput(pages=(), fields=(), pipeline_version="t"))
    assert "table_page_cap" in out.stage_errors["tables"]
    assert "1 skipped" in out.stage_errors["tables"]


def test_reject_out_of_range_keeps_raw_and_other_values() -> None:
    from dataclasses import replace

    from qurylys.extraction.rules.boq import numeric_range_note, reject_out_of_range

    base = build_boq_lines(extract_tables(RP / "rp_multiline_header_item.pdf").tables)[0]
    assert reject_out_of_range(base) is base
    bad = replace(base, quantity=Decimal(10) ** 14)
    fixed = reject_out_of_range(bad)
    assert fixed.quantity is None and fixed.quantity_raw == base.quantity_raw
    assert fixed.unit_price == base.unit_price
    assert "numeric_out_of_range:quantity" in fixed.flags
    note = numeric_range_note([fixed])
    assert note is not None and "quantity=1" in note
