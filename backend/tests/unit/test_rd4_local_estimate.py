"""RD4: the multi-level local estimate form, cost summaries as BoQ rows, gating and validation.

Fixtures are synthetic layout patterns (datasets/synthetic/real_patterns); nothing real is used.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

import pytest

from qurylys.document_processing.tables import extract_tables
from qurylys.document_processing.tables.extract import (
    BBox,
    Cell,
    ExtractedTable,
    TableRow,
    Word,
    _gate_schema,
    _separators,
)
from qurylys.document_processing.tables.vocab import (
    header_role,
    is_cost_summary,
    is_thousand_unit,
)
from qurylys.extraction.rules.boq import (
    BoqLineRecord,
    build_boq_lines,
    lines_for_doc_type,
)
from qurylys.validation import rules
from qurylys.validation.config import ValidationConfig
from qurylys.validation.model import BoqDoc, LineIn

RP = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / "real_patterns"
D = Decimal


def lines_of(name: str) -> list[BoqLineRecord]:
    return build_boq_lines(extract_tables(RP / name).tables)


# ------------------------------------------------------------------ vocabulary of the form


@pytest.mark.parametrize(
    ("text", "role"),
    [
        # Russian: header text assembled over three levels
        ("Количество на единицу по проекту измерения", "quantity"),
        ("Количество Стоимость единицы, тенге на единицу по проекту", "quantity"),
        ("Стоимость единицы, тенге Всего зарплата рабочих- строителей", "unit_price"),
        ("Стоимость единицы, тенге эксплуатация машин", "unit_price"),
        ("Общая стоимость, тенге Всего зарплата рабочих- строителей", "line_total"),
        ("Всего стоимость с накладными расходами и сметной прибылью, тенге", "line_total"),
        ("Шифр норм, код ресурса", "code"),
        ("Наименование работ и затрат", "description"),
        ("Единица измерения", "unit"),
        # Kazakh variants of the same columns
        ("Саны бірлікке жоба бойынша", "quantity"),
        ("Бірлік құны, теңге Барлығы жалақы", "unit_price"),
        ("Жалпы құны, теңге Барлығы жалақы", "line_total"),
        ("Нормалар шифры, ресурс коды", "code"),
        ("Жұмыстар мен шығындардың атауы", "description"),
        ("Өлшем бірлігі", "unit"),
        ("Сметалық құны, мың теңге", "line_total"),
    ],
)
def test_form_header_vocab(text: str, role: str) -> None:
    assert header_role(text) == role


def test_cost_summary_vs_resource_headers() -> None:
    assert is_cost_summary(["№ п/п", "Наименование глав, объектов, работ и затрат", "стоимость"])
    assert is_cost_summary(["№ р/с", "Тараулардың, объектілердің атауы", "Барлығы құны"])
    assert not is_cost_summary(["Шифр", "Наименование ресурсов", "Единица", "стоимость"])
    assert is_thousand_unit(["Сметная стоимость, тыс.", "тенге"])
    assert is_thousand_unit(["Сметалық құны, мың теңге"])
    assert not is_thousand_unit(["Стоимость, тенге"])


# ------------------------------------------------------------------ the local estimate form


@pytest.mark.parametrize(
    ("name", "qty_head", "price_head", "total_head"),
    [
        ("rp_local_estimate_form.pdf", "Количество", "Стоимость единицы", "Общая стоимость"),
        ("rp_local_estimate_form_kk.pdf", "Саны", "Бірлік құны", "Жалпы құны"),
    ],
)
def test_local_estimate_form_columns(
    name: str, qty_head: str, price_head: str, total_head: str
) -> None:
    result = extract_tables(RP / name)
    assert [t.schema for t in result.tables] == ["item", "item"]  # page 2 continues the table
    t = result.tables[0]
    assert t.roles == {
        0: "row_no", 1: "code", 2: "description", 3: "unit",
        4: "quantity", 5: "unit_price", 7: "line_total",
    }  # fmt: skip
    # the quantity column is the project quantity; cost per unit and total cost are told apart
    assert t.header_texts[4].startswith(qty_head)
    assert price_head in t.header_texts[5] and total_head in t.header_texts[7]
    assert 0.5 <= t.confidence < 1.0


@pytest.mark.parametrize("name", ["rp_local_estimate_form.pdf", "rp_local_estimate_form_kk.pdf"])
def test_local_estimate_form_items(name: str) -> None:
    got = lines_of(name)
    items = [ln for ln in got if ln.row_kind == "item"]
    assert [i.item_code for i in items] == [
        "Е99-000101-0001", "Стоимость" if "kk" not in name else "Құны", "Е99-000202-0002",
        "Е99-000303-0003", "1", "Е99-000404-0004", "Е99-000505-0005",
    ]  # fmt: skip
    first = items[0]
    assert (first.quantity, first.unit_price, first.line_total) == (
        D("5.1"),
        D("3849.88"),
        D("19634.39"),
    )  # project quantity, cost per unit, total cost (not the total with overheads 40736)
    assert first.unit_raw == "м2 покрытия"
    # every complete row is arithmetically consistent
    for i in items:
        assert None not in (i.quantity, i.unit_price, i.line_total)
        assert abs(i.quantity * i.unit_price - i.line_total) <= D("0.01") * i.line_total  # type: ignore[operator]
    # wrapped description lines are merged into one item, notes and overhead rows are not items
    assert "на клее" in (first.description or "") or "құрғақ" in (first.description or "")
    assert not any("Коэффициент" in (i.description or "") for i in items)
    assert not any(
        "НР -" in (i.description or "") or "СП -" in (i.description or "") for i in items
    )
    assert len(items) == 7


@pytest.mark.parametrize("name", ["rp_local_estimate_form.pdf", "rp_local_estimate_form_kk.pdf"])
def test_local_estimate_form_sections_and_resource_lines(name: str) -> None:
    got = lines_of(name)
    kinds = [ln.row_kind for ln in got]
    assert kinds.count("section") == 1 and kinds.count("subtotal") == 1
    sub = next(ln for ln in got if ln.row_kind == "subtotal")
    assert sub.line_total == D("39792.98")
    # items after the heading carry its text; the resource line under item 4 is flagged and its
    # two-number quantity ("per unit  per project") resolves to the project quantity
    res = next(ln for ln in got if "resource_subline" in ln.flags)
    assert res.quantity == D("3.125") and "quantity_project_of_two" in res.flags
    assert res.line_total == D("2750.00")


def test_deep_header_does_not_pull_in_the_form_title() -> None:
    t = extract_tables(RP / "rp_local_estimate_form.pdf").tables[0]
    joined = " ".join(t.header_texts.values())
    assert "Составлена" not in joined and "2603" not in joined and "Локальная" not in joined


# ------------------------------------------------------------------ gating and column cuts


def _row(*texts: str) -> TableRow:
    return TableRow(1, tuple(Cell(t, None) for t in texts), (0.0, 0.0, 1.0, 1.0))


def test_gate_keeps_wrapped_item_tables_with_arithmetic_rows() -> None:
    roles = {0: "row_no", 1: "description", 2: "quantity", 3: "unit_price", 4: "line_total"}
    prose = _row("", "описание позиции", "", "", "")
    priced = [_row("1", "а", "2", "10,00", "20,00"), _row("2", "б", "3", "10,00", "30,00")]
    third = _row("3", "в", "4", "5,00", "20,00")
    rows = [*priced, third, *[prose] * 17]  # 3 of 20 rows carry numbers: share 15% < 25%
    assert _gate_schema("item", roles, rows, 0.58) == "item"
    # the same shape without arithmetic (quantity x price != total) stays unrelated
    broken = [_row("1", "а", "2", "10,00", "999,00")] * 3
    assert _gate_schema("item", roles, [*broken, *[prose] * 17], 0.58) == "unrelated"
    # a single consistent row among inconsistent ones does not rescue the table either
    bad = _row("9", "х", "2", "10,00", "999,00")
    mixed = [*priced, third, bad, *[prose] * 16]
    assert _gate_schema("item", roles, mixed, 0.58) == "unrelated"


def _word(text: str, x0: float, x1: float, y: float) -> Word:
    box: BBox = (x0, y, x1, y + 8.0)
    return Word(text, box)


def test_column_cut_ignores_full_width_note_lines() -> None:
    # centres of columns 3 and 4 at 100 and 200; data lines keep 140..160 empty, but two note
    # lines run through the whole width and used to hide the gap (no zero-coverage stretch left)
    data = [
        [_word("aaa", 90.0, 138.0, 10.0 * i), _word("9", 162.0, 195.0, 10.0 * i)] for i in range(6)
    ]
    notes = [[_word("long note text across", 20.0, 260.0, 100.0 + 10.0 * i)] for i in range(2)]
    cuts = _separators([100.0, 200.0], [*data, *notes])
    assert cuts[0][1] == pytest.approx(150.0, abs=1.0)


# ------------------------------------------------------------------ cost summaries


@pytest.mark.parametrize(
    ("name", "heading", "total_label"),
    [
        ("rp_cost_summary.pdf", "Глава 1. Подготовка территории", "ИТОГО ПО ГЛАВАМ 1-2"),
        ("rp_cost_summary_kk.pdf", "1-тарау. Аумақты дайындау", "1-2 ТАРАУЛАР БОЙЫНША ЖИЫНЫ"),
    ],
)
def test_cost_summary_becomes_section_and_total_rows(
    name: str, heading: str, total_label: str
) -> None:
    got = lines_of(name)
    assert [t.schema for t in extract_tables(RP / name).tables] == ["summary"]
    assert {ln.row_kind for ln in got} == {"section", "subtotal", "total"}
    assert not any(ln.row_kind == "item" for ln in got)
    assert got[0].row_kind == "section" and got[0].description == heading
    assert got[0].line_total is None
    total = got[-1]
    assert total.row_kind == "total" and total.description == total_label
    assert total.line_total == D("4293180.801")  # as printed: thousands stay thousands
    assert total.line_total_raw == "4 293 180,801"
    for ln in got:
        assert ln.quantity is None and ln.unit_price is None
        assert ln.quantity_raw is None and ln.unit_price_raw is None
        assert "table_schema:summary" in ln.flags and "cost_unit:thousand" in ln.flags
        assert ln.cells  # evidence cells are kept
    sub = [ln for ln in got if ln.row_kind == "subtotal"]
    assert [s.line_total for s in sub] == [
        D("5043.897"), D("5043.897"), D("4288136.904"), D("4288136.904"),
    ]  # fmt: skip
    assert all(s.section for s in sub)


def test_cost_summary_without_thousand_in_header_has_no_flag() -> None:
    # the older fixture says "тыс. тенге" too; strip it from the header to check the flag logic
    t = extract_tables(RP / "rp_cost_summary.pdf").tables[0]
    t.header_texts = {
        k: v.replace("тыс.", "").replace("тенге", "") for k, v in t.header_texts.items()
    }
    got = build_boq_lines([t])
    assert got and not any("cost_unit:thousand" in ln.flags for ln in got)


def _summary_table(rows: list[list[str]]) -> ExtractedTable:
    header = {0: "№ п/п", 1: "Наименование глав, объектов, работ и затрат", 2: "Всего, тыс. тенге"}
    return ExtractedTable(
        1, "borderless", {0: "row_no", 1: "description", 2: "line_total"},
        [_row(*r) for r in rows], None, (0.0, 0.0, 1.0, 1.0), None, "summary", 1.0, header,
    )  # fmt: skip


def test_summary_amounts_in_every_notation_are_parsed_never_rescaled() -> None:
    table = _summary_table(
        [
            ["", "Глава 1. Объекты", ""],
            ["1", "Здание", "1 555,000 11 894,029"],  # two amounts: the last is the total
            ["2", "Сети", "2,709,861.657"],  # US-style grouping
            ["", "Всего по главе 1 3595.738", ""],  # amount glued to the label
            ["", "Итого по главам 1-7", "-- -- 3595.738"],
            ["", "Нормативная трудоемкость, тыс. чел-ч", "342,666"],  # not money: dropped
            ["3", "2", "318051"],  # stamp / page number: no letters, dropped
        ]
    )
    got = build_boq_lines([table])
    assert [(ln.row_kind, ln.description, ln.line_total) for ln in got] == [
        ("section", "Глава 1. Объекты", None),
        ("subtotal", "Здание", D("11894.029")),
        ("subtotal", "Сети", D("2709861.657")),
        ("subtotal", "Всего по главе 1", D("3595.738")),
        ("total", "Итого по главам 1-7", D("3595.738")),
    ]
    assert "summary_total_rightmost" in got[1].flags
    assert "summary_total_from_description" in got[3].flags


def test_wrapped_summary_line_is_merged_into_the_row_above() -> None:
    table = _summary_table(
        [["1", "Строительство здания", "100,000"], ["", "и благоустройство территории", ""]]
    )
    (only,) = build_boq_lines([table])
    assert only.description == "Строительство здания и благоустройство территории"
    assert "continuation_merged" in only.flags


def test_resource_and_unrelated_tables_stay_skipped() -> None:
    for name in ("rp_resource_table.pdf", "rp_prose_table.pdf"):
        assert build_boq_lines(extract_tables(RP / name).tables) == []


def test_summary_rows_follow_the_doc_type_policy() -> None:
    got = lines_for_doc_type(lines_of("rp_cost_summary.pdf"), "boq")
    assert len(got[0]) == 7 and got[1] is None
    kept, note = lines_for_doc_type(lines_of("rp_cost_summary.pdf"), "unknown")
    assert kept == () and note is not None
    kept, note = lines_for_doc_type(lines_of("rp_cost_summary.pdf"), "contract")
    assert kept == () and note is not None


# ------------------------------------------------------------------ validation


def _line(rec: BoqLineRecord, row: int) -> LineIn:
    return LineIn(
        row_index=row,
        row_kind=rec.row_kind,
        page_no=1,
        item_code=rec.item_code,
        description=rec.description,
        unit_raw=rec.unit_raw,
        unit_normalized=rec.unit_normalized,
        quantity=rec.quantity,
        unit_price=rec.unit_price,
        line_total=rec.line_total,
        quantity_raw=rec.quantity_raw,
        unit_price_raw=rec.unit_price_raw,
        line_total_raw=rec.line_total_raw,
        section=rec.section,
        flags=rec.flags,
        row_bbox=(0.0, 0.0, 1.0, 1.0),
        cells={},
        boq_line_id=uuid.uuid4(),
    )


def test_summary_rows_never_feed_item_sum_subtotal_or_vat_checks() -> None:
    items = [ln for ln in lines_of("rp_local_estimate_form.pdf") if ln.row_kind == "item"]
    summary = lines_of("rp_cost_summary.pdf")
    doc_lines = [*items, *summary]
    doc = BoqDoc(uuid.uuid4(), "mixed.pdf", tuple(_line(r, i) for i, r in enumerate(doc_lines)))
    drafts = rules.boq_findings(doc, ValidationConfig())
    ids = {d.rule_id for d in drafts}
    # the summary "total" (4 293 180,801 thousand) is not compared with the sum of the items
    assert "boq.sum_total.v1" not in ids and "boq.subtotal.v1" not in ids
    assert "boq.vat_total.v1" not in ids
    # ...and the document still counts as having a total missing (summary total is not a BoQ total)
    assert "boq.total_missing.v1" in ids


def test_summary_only_document_reports_no_item_lines() -> None:
    doc = BoqDoc(
        uuid.uuid4(),
        "summary.pdf",
        tuple(_line(r, i) for i, r in enumerate(lines_of("rp_cost_summary.pdf"))),
    )
    assert [d.rule_id for d in rules.boq_findings(doc, ValidationConfig())] == ["boq.no_lines.v1"]
