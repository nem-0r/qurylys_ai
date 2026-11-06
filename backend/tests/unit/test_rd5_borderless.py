"""RD5: unit-column overflow in borderless tables, signature blocks, thousand-scale totals.

Fixtures are synthetic layout patterns (datasets/synthetic/real_patterns); nothing real is used.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing.tables import extract_tables
from qurylys.document_processing.tables.extract import ExtractedTable, _lines_of, page_words
from qurylys.document_processing.tables.units import normalize_unit, split_trailing_unit
from qurylys.extraction.rules.boq import BoqLineRecord, build_boq_lines, is_signature_block
from qurylys.validation import rules
from qurylys.validation.config import ValidationConfig
from qurylys.validation.model import BoqDoc, LineIn

RP = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / "real_patterns"


def lines_of(name: str) -> list[BoqLineRecord]:
    return build_boq_lines(extract_tables(RP / name).tables)


def items(name: str) -> list[BoqLineRecord]:
    return [ln for ln in lines_of(name) if ln.row_kind == "item"]


# ------------------------------------------------------------------ 1. unit overflow


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("РК т", ("РК", "т")),
        ("мм кг", ("мм", "кг")),
        ("с м3", ("с", "м3")),
        ("марки БНД т", ("марки БНД", "т")),
        ("535- т", ("535-", "т")),
        ("СТ РК ISO т", ("СТ РК ISO", "т")),
        ("грунта до 5 м м³ грунта", ("грунта до 5 м", "м³ грунта")),
        ("диаметр 400 мм м", ("диаметр 400 мм", "м")),
        ("по чел.-ч", ("по", "чел.-ч")),
        ("РК 100 м2", ("РК", "100 м2")),
    ],
)
def test_split_trailing_unit_splits_words_from_known_unit(
    raw: str, expected: tuple[str, str]
) -> None:
    assert split_trailing_unit(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "м3",  # already a unit
        "100 м2",
        "м3 грунта",  # unit + description overflow is read by normalize_unit
        "м3, маш.-ч",  # two units: ambiguous, never split
        "конструкций",  # no known unit at all
        "шкаф",
        "",
        "тенге",  # currency is never a unit
        "т енге",
    ],
)
def test_split_trailing_unit_leaves_these_alone(raw: str) -> None:
    assert split_trailing_unit(raw) is None


def _row_words(table: ExtractedTable, page: pymupdf.Page, row_bbox: tuple[float, ...]) -> str:
    words = [
        w
        for w in page_words(page)
        if row_bbox[1] - 1 <= (w.bbox[1] + w.bbox[3]) / 2 <= row_bbox[3] + 1
    ]
    return "".join(w.text for ln in _lines_of(words) for w in ln)


def test_overflow_words_return_to_description_and_no_character_is_lost() -> None:
    result = extract_tables(RP / "rp_unit_overflow.pdf")
    doc = pymupdf.open(RP / "rp_unit_overflow.pdf")
    checked = 0
    for t in result.tables:
        page = doc[t.page_no - 1]
        for row in t.rows:
            joined = "".join("".join(c.text.split()) for c in row.cells)
            assert joined == "".join(_row_words(t, page, row.bbox).split())
            checked += 1
    assert checked == 10


def test_overflow_rows_get_clean_units() -> None:
    got = items("rp_unit_overflow.pdf")
    by_code = {i.item_code: i for i in got}
    assert len(got) == 10
    first = by_code["АБ-01-001"]
    assert (first.unit_raw, first.unit_normalized) == ("т", "т")
    assert first.description == "Арматура периодического профиля класса А-III СТ РК"
    second = by_code["АБ-01-002"]
    assert (second.unit_raw, second.unit_normalized) == ("кг", "кг")
    assert second.description == "Электроды марки УОНИ-13/45 диаметром 4 мм"
    third = by_code["АБ-01-003"]
    assert (third.unit_raw, third.unit_normalized) == ("м3", "м3")
    assert third.description is not None and third.description.endswith("креплений с")
    # continuation page: the carried bands apply, the overflow word still goes back
    nine = by_code["АБ-02-001"]
    assert (nine.unit_raw, nine.description) == ("т", "Сталь листовая марки БНД СТ")


def test_clean_units_are_untouched() -> None:
    by_code = {i.item_code: i for i in items("rp_unit_overflow.pdf")}
    assert by_code["АБ-01-004"].unit_raw == "м3"
    assert by_code["АБ-01-005"].unit_raw == "100 м2"
    assert by_code["АБ-01-005"].unit_normalized == "100 м2"
    assert by_code["АБ-01-006"].unit_raw == "м3 грунта"
    assert by_code["АБ-01-006"].description == "Планировка площади"
    ambiguous = by_code["АБ-01-007"]  # two units in one cell: kept as printed, not guessed
    assert ambiguous.unit_raw == "м3, маш.-ч"
    assert ambiguous.unit_normalized is None
    assert ambiguous.description == "Монтаж трубы"


def test_overflow_fixture_has_no_unknown_unit_except_the_ambiguous_cell() -> None:
    unknown = [i.item_code for i in items("rp_unit_overflow.pdf") if i.unit_normalized is None]
    assert unknown == ["АБ-01-007"]


def test_arithmetic_is_unchanged_by_the_unit_repair() -> None:
    for i in items("rp_unit_overflow.pdf")[:3]:
        assert i.quantity is not None and i.unit_price is not None and i.line_total is not None
        assert i.quantity * i.unit_price == i.line_total


def test_split_agrees_with_normalize_unit_for_the_tail() -> None:
    split = split_trailing_unit("РК т")
    assert split is not None and normalize_unit(split[1]) == "т"


# ------------------------------------------------------------------ 2. signature blocks


@pytest.mark.parametrize(
    "text",
    [
        "Составил",
        "Проверил",
        "Фамилия И.О.",
        "М.П.",
        "Утверждаю",
        "Главный инженер проекта",
        "Главный инженер проекта Бектуров А.Б.",
        "Жасаған",
        "Тексерген",
        "Тексерген Сидоров П.Р.",
        "Утверждаю М.П.",
        "должность, подпись (инициалы, фамилия) Жандильдина У.К.",
        "Составил ________ Иванов И.И.",
        "долж ност ь, подпись (инициалы, фамилия)",  # letter groups split by the text layer
    ],
)
def test_signature_vocabulary_is_recognised(text: str) -> None:
    assert is_signature_block(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Проверка герметичности швов",
        "Составил акт приемки скрытых работ",
        "Составил 2 экземпляра",  # any digit: not a signature line
        "Главный инженер проекта 5 чел.-ч",
        "Устройство основания",
        "Итого по смете",
        "Утверждаю смету на 12 м3",
    ],
)
def test_ordinary_rows_are_not_signature_blocks(text: str) -> None:
    assert not is_signature_block(text)


def test_signature_rows_are_not_item_lines() -> None:
    got = lines_of("rp_signature_block.pdf")
    labels = " ".join((ln.description or "") for ln in got)
    for word in ("Составил", "Проверил", "Утверждаю", "Жасаған", "Тексерген", "Фамилия", "М.П."):
        assert word not in labels
    assert [ln.row_kind for ln in got] == ["item", "item", "item", "total"]
    assert got[2].description == "Проверка герметичности швов"  # a lookalike item is kept
    assert not any("Сидоров" in (ln.unit_raw or "") for ln in got)


# ------------------------------------------------------------------ 3. thousand-scale totals


def _line(r: BoqLineRecord, row: int) -> LineIn:
    return LineIn(
        row,
        r.row_kind,
        r.page_no,
        r.item_code,
        r.description,
        r.unit_raw,
        r.unit_normalized,
        r.quantity,
        r.unit_price,
        r.line_total,
        r.quantity_raw,
        r.unit_price_raw,
        r.line_total_raw,
        r.section,
        r.flags,
        r.row_bbox,
        r.cells_json(),
    )


def _doc(name: str) -> BoqDoc:
    lines = tuple(_line(r, i) for i, r in enumerate(lines_of(name)))
    return BoqDoc(uuid.uuid4(), name, lines)


def _arithmetic(name: str) -> list[tuple[str, str]]:
    return [
        (d.category, d.severity)
        for d in rules.boq_findings(_doc(name), ValidationConfig())
        if d.rule_id == "boq.line_arithmetic.v1"
    ]


def test_thousand_header_flags_the_lines_and_downgrades_the_finding() -> None:
    got = items("rp_thousand_header.pdf")
    assert got and all("cost_unit:thousand" in i.flags for i in got)
    assert all("cost_unit_evidence:header" in i.flags for i in got)
    assert _arithmetic("rp_thousand_header.pdf") == [("requires_review", "warning")] * 2
    # stored values are never rescaled
    assert str(got[0].line_total) == "50.000"


def test_thousand_unit_note_above_the_table_counts_as_page_evidence() -> None:
    got = items("rp_thousand_page_note.pdf")
    assert got and all("cost_unit:thousand" in i.flags for i in got)
    assert all("cost_unit_evidence:page_note" in i.flags for i in got)
    assert _arithmetic("rp_thousand_page_note.pdf") == [("requires_review", "warning")] * 2


def test_stamp_sentence_is_not_evidence_for_the_line_totals() -> None:
    got = items("rp_thousand_stamp_only.pdf")
    assert got and not any(f.startswith("cost_unit") for i in got for f in i.flags)
    assert _arithmetic("rp_thousand_stamp_only.pdf") == [("arithmetic_mismatch", "error")] * 2


def test_ordinary_tables_get_no_cost_unit_flag() -> None:
    for name in ("rp_multiline_header_item.pdf", "rp_unit_overflow.pdf"):
        assert not any(f.startswith("cost_unit") for i in items(name) for f in i.flags)
