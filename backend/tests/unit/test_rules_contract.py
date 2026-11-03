# ruff: noqa: RUF001
"""Contract rules: golden sidecars (ru/kk/mixed/rotated) and inline edge cases."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from qurylys.document_processing.pdf import TextBlock, TextLine, TextSpan
from qurylys.document_processing.pipeline import PipelineStatus, run
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.rules.contract import extract_contract_fields
from qurylys.extraction.rules.text import PageText

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"
FIELDS = [
    "contract_number", "contract_date", "customer", "contractor",
    "total_amount", "currency", "completion_deadline",
]  # fmt: skip


def page_of(*lines: str, page_no: int = 1) -> PageText:
    """PageText from plain lines; each line is one span at y = 10 * index."""
    out: list[TextLine] = []
    for i, text in enumerate(lines):
        bbox = (0.0, 10.0 * i, 400.0, 10.0 * i + 9)
        span = TextSpan(span_id=f"s{i}", text=text, bbox=bbox)
        out.append(TextLine(line_id=f"l{i}", text=text, bbox=bbox, spans=[span]))
    block = TextBlock(block_id="b0", page_no=page_no, text="\n".join(lines),
                      bbox=(0, 0, 400, 10.0 * len(lines)), lines=out)  # fmt: skip
    return PageText.from_blocks(page_no, 595, 842, [block])


def extract(*lines: str) -> dict[str, ExtractedField]:
    return {f.field_name: f for f in extract_contract_fields([page_of(*lines)])}


# ------------------------------------------------------------------ goldens


@pytest.mark.parametrize(
    "name", ["contract_ru", "contract_kk", "contract_mixed", "contract_ru_rotated90"]
)
def test_rules_match_golden(name: str) -> None:
    golden = json.loads((SYN / f"{name}.json").read_text(encoding="utf-8"))
    result = run(SYN / f"{name}.pdf")
    assert result.status is PipelineStatus.COMPLETED
    page = golden["pages"][0]
    by_name = {f.field_name: f for f in result.fields}
    assert list(by_name) == FIELDS
    for field_name, expected in golden["expected"].items():
        f = by_name[field_name]
        assert f.status is FieldStatus.FOUND, field_name
        assert f.normalized_value == expected, field_name
        assert f.method == "rule" and f.rule_id
        ev = f.evidence
        assert ev is not None and ev.page_no == 1
        assert (ev.page_width, ev.page_height) == (page["width"], page["height"])
        x0, y0, x1, y1 = ev.bbox
        assert 0 <= x0 < x1 <= ev.page_width and 0 <= y0 < y1 <= ev.page_height
        assert f.raw_value and ev.text_span == f.raw_value


def test_evidence_text_is_where_the_bbox_says() -> None:
    """Number evidence must be the span text of the title line (top of page)."""
    r = run(SYN / "contract_ru.pdf")
    num = next(f for f in r.fields if f.field_name == "contract_number")
    assert num.evidence is not None
    assert num.evidence.text_span == "15/СМР-2025"
    assert num.evidence.bbox[1] < 100  # title is near the top (top-left origin)


def test_rotated_evidence_bbox_is_in_displayed_space() -> None:
    up = next(f for f in run(SYN / "contract_ru.pdf").fields if f.field_name == "contract_number")
    rot = next(
        f
        for f in run(SYN / "contract_ru_rotated90.pdf").fields
        if f.field_name == "contract_number"
    )
    assert up.evidence is not None and rot.evidence is not None
    ux0, uy0, ux1, uy1 = up.evidence.bbox
    # rotate 90 clockwise: (x, y) -> (H - y, x), H = 842
    assert rot.evidence.bbox == pytest.approx((842 - uy1, ux0, 842 - uy0, ux1), abs=0.05)


def test_scanned_like_yields_explicit_not_found() -> None:
    r = run(SYN / "scanned_like.pdf")
    assert [f.field_name for f in r.fields] == FIELDS
    for f in r.fields:
        assert f.status is FieldStatus.NOT_FOUND
        assert f.raw_value is None and f.normalized_value is None and f.evidence is None


def test_decimal_serialized_as_string() -> None:
    r = run(SYN / "contract_kk.pdf")
    amount = next(f for f in r.fields if f.field_name == "total_amount")
    assert amount.normalized_value == "3480500.50"
    assert json.loads(amount.model_dump_json())["normalized_value"] == "3480500.50"


def test_generator_reproduces_goldens(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "make_synthetic_pdfs",
        Path(__file__).resolve().parents[2] / "scripts" / "make_synthetic_pdfs.py",
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import sys

    argv = sys.argv
    sys.argv = ["x", "--out", str(tmp_path)]
    try:
        mod.main()
    finally:
        sys.argv = argv
    for name in ("contract_ru", "contract_kk", "contract_mixed", "contract_ru_rotated90"):
        assert (tmp_path / f"{name}.json").read_text(encoding="utf-8") == (
            SYN / f"{name}.json"
        ).read_text(encoding="utf-8")
        fresh = {f.field_name: f.normalized_value for f in run(tmp_path / f"{name}.pdf").fields}
        gold = json.loads((SYN / f"{name}.json").read_text(encoding="utf-8"))["expected"]
        assert fresh == gold


# ------------------------------------------------------------------ inline edge cases


def test_nothing_is_guessed_on_unrelated_text() -> None:
    got = extract("Протокол совещания", "Присутствовали: Иванов, Петров", "Итого 3 пункта")
    assert all(f.status is FieldStatus.NOT_FOUND for f in got.values())


def test_contract_word_without_number_sign_is_not_found() -> None:
    assert extract("Договор подряда заключён 15.03.2025")["contract_number"].status is (
        FieldStatus.NOT_FOUND
    )


@pytest.mark.parametrize(
    ("line", "number"),
    [
        ("Договор № 12 от 01.02.2025", "12"),
        ("ДОГОВОР ПОДРЯДА № 15/СМР-2025", "15/СМР-2025"),
        ("Договор No 77-А.", "77-А"),
        ("Шарт № 5/ҚҰР", "5/ҚҰР"),
        ("ШАРТ №ӘБ-12", "ӘБ-12"),
    ],
)
def test_contract_number(line: str, number: str) -> None:
    assert extract(line)["contract_number"].normalized_value == number


def test_date_prefers_the_one_after_number_and_skips_invalid() -> None:
    got = extract("Справка от 01.01.2020", "Договор № 5", "31.02.2025 и «02» апреля 2025 г.")
    assert got["contract_date"].normalized_value == "2025-04-02"
    assert got["contract_date"].rule_id == "contract_date.after_number.v1"


def test_date_fallback_when_no_number() -> None:
    got = extract("Заключён «02» апреля 2025 г.")
    assert got["contract_date"].normalized_value == "2025-04-02"
    assert got["contract_date"].rule_id == "contract_date.first_in_page.v1"


@pytest.mark.parametrize(
    ("line", "amount", "currency"),
    [
        ("Общая стоимость работ составляет 1 250 000,00 тенге", "1250000.00", "KZT"),
        ("Цена договора: 900 000 ₸", "900000.00", "KZT"),
        ("Сумма договора 5 000 000 (пять миллионов) KZT", "5000000.00", "KZT"),
        ("Жалпы құны 2 500,75 теңге", "2500.75", "KZT"),
        ("Шарт бағасы: 1,250,000.50 тг.", "1250000.50", "KZT"),
    ],
)
def test_amount_and_currency(line: str, amount: str, currency: str) -> None:
    got = extract(line)
    assert got["total_amount"].normalized_value == amount
    assert got["currency"].normalized_value == currency
    assert got["total_amount"].evidence is not None


def test_amount_without_currency_leaves_currency_not_found() -> None:
    got = extract("Общая стоимость работ составляет 1 000 000,00 НДС 12%")
    assert got["total_amount"].normalized_value == "1000000.00"
    assert got["currency"].status is FieldStatus.NOT_FOUND


def test_amount_requires_label() -> None:
    got = extract("Мы заплатили 1 000 000 тенге за что-то")
    assert got["total_amount"].status is FieldStatus.NOT_FOUND


def test_amount_across_wrapped_line_currency() -> None:
    got = extract(
        "Общая стоимость работ составляет 1 250 000,00 (один миллион двести пятьдесят",
        "тысяч) тенге, включая НДС.",
    )
    assert got["total_amount"].normalized_value == "1250000.00"
    assert got["currency"].normalized_value == "KZT"


@pytest.mark.parametrize(
    ("lines", "customer", "contractor"),
    [
        (
            (
                "ТОО «Альфа», именуемое в дальнейшем «Заказчик», и",
                "ИП «Бета», именуемый в дальнейшем «Подрядчик»,",
            ),
            ("ТОО", "Альфа"),
            ("ИП", "Бета"),
        ),
        (
            ("Заказчик: АО «Гамма»", "Подрядчик — ТОО «Дельта Строй»"),
            ("АО", "Гамма"),
            ("ТОО", "Дельта Строй"),
        ),
        (
            (
                "ЖШС «Ә-Құрылыс», бұдан әрі «Тапсырыс беруші» деп аталады,",
                "АҚ «Өнім», бұдан әрі «Мердігер»",
            ),
            ("ЖШС", "Ә-Құрылыс"),
            ("АҚ", "Өнім"),
        ),
        (
            ("Тапсырыс беруші: ЖШС «Альфа»", "Мердігер:", "АҚ «Бета»"),
            ("ЖШС", "Альфа"),
            ("АҚ", "Бета"),
        ),
    ],
)
def test_parties(
    lines: tuple[str, ...], customer: tuple[str, str], contractor: tuple[str, str]
) -> None:
    got = extract(*lines)
    assert got["customer"].normalized_value == {"legal_form": customer[0], "name": customer[1]}
    assert got["contractor"].normalized_value == {
        "legal_form": contractor[0],
        "name": contractor[1],
    }


def test_party_without_legal_form_not_found() -> None:
    got = extract("Заказчик: Иванов И.И.")
    assert got["customer"].status is FieldStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Срок выполнения работ: до 31.12.2025 г.", {"kind": "date", "date": "2025-12-31"}),
        (
            "Срок выполнения работ — 90 (девяносто) календарных дней",
            {"kind": "duration", "amount": 90, "unit": "calendar_day"},
        ),
        (
            "Срок выполнения работ: 45 рабочих дней с даты аванса",
            {"kind": "duration", "amount": 45, "unit": "working_day"},
        ),
        ("Срок завершения работ 6 месяцев", {"kind": "duration", "amount": 6, "unit": "month"}),
        (
            "Жұмыстарды орындау мерзімі: 2025 жылғы «20» желтоқсан",
            {"kind": "date", "date": "2025-12-20"},
        ),
        (
            "Орындау мерзімі: 60 жұмыс күні",
            {"kind": "duration", "amount": 60, "unit": "working_day"},
        ),
        ("Срок выполнения работ: 30 дней", {"kind": "duration", "amount": 30, "unit": "day"}),
    ],
)
def test_completion_deadline(line: str, expected: dict[str, Any]) -> None:
    assert extract(line)["completion_deadline"].normalized_value == expected


def test_deadline_label_without_value_not_found() -> None:
    assert extract("Срок выполнения работ определяется сторонами")[
        "completion_deadline"
    ].status is (FieldStatus.NOT_FOUND)


def test_party_evidence_is_the_organisation_only() -> None:
    got = extract("Заказчик:", "ТОО «Альфа»")
    ev = got["customer"].evidence
    assert ev is not None
    assert got["customer"].raw_value == ev.text_span == "ТОО «Альфа»"
    assert ev.bbox == (0.0, 10.0, 400.0, 19.0)


def test_evidence_bbox_is_union_of_spans() -> None:
    got = extract("Срок выполнения работ: 90 (девяносто)", "календарных дней")
    ev = got["completion_deadline"].evidence
    assert ev is not None
    assert ev.bbox == (0.0, 0.0, 400.0, 19.0)  # lines 0 and 1
    assert "календарных дней" in ev.text_span


def test_nbsp_offsets_preserved() -> None:
    page = page_of("Цена договора: 1 000 тенге")
    f = next(x for x in extract_contract_fields([page]) if x.field_name == "total_amount")
    assert f.evidence is not None
    assert page.text[f.evidence.char_start : f.evidence.char_end] == "1 000"
