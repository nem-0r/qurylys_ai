"""Regression tests for the Codex review of the rule extractors (findings #3, #5-#19)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from qurylys.document_processing.pdf import TextBlock, TextLine, TextSpan
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.rules.contract import extract_contract_fields
from qurylys.extraction.rules.normalize import format_decimal, parse_amount, parse_date
from qurylys.extraction.rules.text import PageText


def page_of(*lines: str) -> PageText:
    out: list[TextLine] = []
    for i, text in enumerate(lines):
        bbox = (0.0, 10.0 * i, 400.0, 10.0 * i + 9)
        span = TextSpan(span_id=f"s{i}", text=text, bbox=bbox)
        out.append(TextLine(line_id=f"l{i}", text=text, bbox=bbox, spans=[span]))
    block = TextBlock(block_id="b0", page_no=1, text="\n".join(lines),
                      bbox=(0, 0, 400, 10.0 * len(lines)), lines=out)  # fmt: skip
    return PageText.from_blocks(1, 595, 842, [block])


def extract(*lines: str) -> dict[str, ExtractedField]:
    return {f.field_name: f for f in extract_contract_fields([page_of(*lines)])}


def amount(*lines: str) -> str | None:
    f = extract(*lines)["total_amount"]
    return str(f.normalized_value) if f.status is FieldStatus.FOUND else None


def deadline(*lines: str) -> object:
    f = extract(*lines)["completion_deadline"]
    return f.normalized_value if f.status is FieldStatus.FOUND else None


def iso_date(*lines: str) -> str | None:
    f = extract(*lines)["contract_date"]
    return str(f.normalized_value) if f.status is FieldStatus.FOUND else None


# ---- #3 multipliers
@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Общая стоимость: 1,5 млн тенге", "1500000.00"),
        ("Общая стоимость: 2 тыс. тенге", "2000.00"),
        ("Общая стоимость: 3 млрд тенге", "3000000000.00"),
        ("Жалпы құны: 1,5 млн теңге", "1500000.00"),
        ("Жалпы құны: 7 мың теңге", "7000.00"),
        ("Общая стоимость: 1,5 трлн тенге", None),
    ],
)
def test_finding3_multipliers(line: str, expected: str | None) -> None:
    assert amount(line) == expected


def test_finding3_currency_after_multiplier() -> None:
    assert extract("Общая стоимость: 1,5 млн тенге")["currency"].normalized_value == "KZT"


# ---- #5 full numeric token
def test_finding5_malformed_group_rejected() -> None:
    assert amount("Общая стоимость: 1234 567,89 тенге") is None


def test_finding5_apostrophe_grouping() -> None:
    assert amount("Общая стоимость: 1'250'000 тенге") == "1250000.00"


# ---- #6 negative
def test_finding6_negative_rejected_with_reason() -> None:
    f = extract("Общая стоимость: -100 тенге")["total_amount"]
    assert f.status is FieldStatus.NOT_FOUND
    assert f.reason and "negative" in f.reason


# ---- #7 clause refs / percentages
def test_finding7_clause_reference_skipped() -> None:
    assert amount("Сумма договора согласно пункту 3.1 составляет 1 000 000 тенге") == "1000000.00"


def test_finding7_percentage_not_taken_as_amount() -> None:
    assert amount("Общая стоимость: не более 10% от 1 000 000 тенге") is None


# ---- #8 line breaks
def test_finding8_break_between_label_and_value() -> None:
    assert amount("Общая стоимость:", "1 250 000 тенге") == "1250000.00"


def test_finding8_break_inside_digit_groups() -> None:
    assert amount("Общая стоимость: 1 250", "000 тенге") == "1250000.00"


def test_finding8_break_does_not_glue_following_number() -> None:
    assert amount("Сумма договора 1 000 000", "100 дней") == "1000000.00"


# ---- #9 precision
def test_finding9_huge_amount_does_not_break_rules() -> None:
    v = parse_amount("123456789012345678901234567890")
    assert v is not None
    assert format_decimal(v) == "123456789012345678901234567890.00"
    assert amount("Общая стоимость: 123456789012345678901234567890 тенге") is not None
    assert format_decimal(Decimal("1.5")) == "1.50"


# ---- #10/#11 contract date
def test_finding10_header_date_before_number_wins() -> None:
    got = iso_date("Договор от 15.03.2025 № 7", "Срок выполнения работ до 31.12.2025")
    assert got == "2025-03-15"


def test_finding10_date_after_number() -> None:
    got = iso_date("Договор № 7 от 15 марта 2025 г.", "Срок выполнения работ до 31.12.2025")
    assert got == "2025-03-15"


def test_finding11_no_unconditional_first_date() -> None:
    assert iso_date("Срок выполнения работ: до 31.12.2025") is None


def test_finding11_city_date_line_still_found() -> None:
    assert iso_date("г. Астана «15» марта 2025 г.", "Заказчик ...") == "2025-03-15"


# ---- #12 ranges
def test_finding12_range_picks_end() -> None:
    d = deadline("Срок выполнения работ: с 01.03.2025 до 31.12.2025")
    assert d == {"kind": "date", "date": "2025-12-31"}


def test_finding12_start_only_is_not_a_deadline() -> None:
    assert deadline("Срок выполнения работ: с 01.03.2025") is None


def test_finding12_kazakh_range() -> None:
    d = deadline("Орындау мерзімі: 01.03.2025 бастап 31.12.2025 дейін")
    assert d == {"kind": "date", "date": "2025-12-31"}


# ---- #13 clause bounded windows, years
def test_finding13_years_unit_and_no_borrowing() -> None:
    d = deadline("Срок выполнения работ: 1 год. Гарантия: 30 дней")
    assert d == {"kind": "duration", "amount": 1, "unit": "year"}


def test_finding13_does_not_borrow_next_clause() -> None:
    assert deadline("Срок выполнения работ: согласно графику.", "Гарантия: 30 дней") is None


# ---- #14 duration boundaries
def test_finding14_no_suffix_match() -> None:
    assert deadline("Срок выполнения работ: 10000 дней") is None


def test_finding14_zero_rejected() -> None:
    assert deadline("Срок выполнения работ: 0 дней") is None


# ---- #15 roles
def test_finding15_subcontractor_is_not_contractor() -> None:
    f = extract("Субподрядчик: ТОО «Бета»")["contractor"]
    assert f.status is FieldStatus.NOT_FOUND


def test_finding15_kazakh_subcontractor() -> None:
    assert extract("Қосалқы мердігер: ЖШС «Бета»")["contractor"].status is FieldStatus.NOT_FOUND


def test_finding15_contractor_still_found() -> None:
    f = extract("Подрядчик: ТОО «Бета»")["contractor"]
    assert f.normalized_value == {"legal_form": "ТОО", "name": "Бета"}


# ---- #16 currency
def test_finding16_currency_immediately_after_amount() -> None:
    f = extract("Общая стоимость: 1 000 USD. Пени уплачиваются в тенге")["currency"]
    assert f.normalized_value == "USD"


def test_finding16_no_currency_not_borrowed() -> None:
    f = extract("Общая стоимость: 1 000", "Пени уплачиваются в тенге")["currency"]
    assert f.status is FieldStatus.NOT_FOUND


def test_currency_after_parenthesised_words() -> None:
    f = extract("Общая стоимость: 1 250 000 (один миллион двести пятьдесят тысяч) тенге")
    assert f["currency"].normalized_value == "KZT"


# ---- #17 date boundaries
@pytest.mark.parametrize("text", ["115.03.2025", "15.03.20250", "1.15.03.2025"])
def test_finding17_corrupt_date_tokens_rejected(text: str) -> None:
    assert parse_date(text) is None


def test_finding17_valid_still_parses() -> None:
    assert parse_date("от 15.03.2025.") == date(2025, 3, 15)


# ---- #18 Kazakh
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2025 жылдың 15 наурызы", date(2025, 3, 15)),
        ("2025 жылдың 1 қыркүйегі", date(2025, 9, 1)),
        ("2025 жылғы «15» наурыз", date(2025, 3, 15)),
        ("15 наурыздағы 2025 ж.", date(2025, 3, 15)),
        ("«10» қаңтардан 2025 ж.", date(2025, 1, 10)),
    ],
)
def test_finding18_kazakh_forms(text: str, expected: date | None) -> None:
    assert parse_date(text) == expected


# ---- #19 org order
def test_finding19_form_after_name() -> None:
    f = extract("«Бета» ЖШС, бұдан әрі «Мердігер»")["contractor"]
    assert f.status is FieldStatus.FOUND
    assert f.normalized_value == {"legal_form": "ЖШС", "name": "Бета"}


def test_finding19_form_before_name_still_works() -> None:
    f = extract("ТОО «Альфа», в дальнейшем «Заказчик»")["customer"]
    assert f.normalized_value == {"legal_form": "ТОО", "name": "Альфа"}


def test_evidence_still_present() -> None:
    f = extract("Общая стоимость: 1,5 млн тенге")["total_amount"]
    assert f.evidence is not None and "1,5" in f.evidence.text_span
    assert isinstance(PageText, type)
