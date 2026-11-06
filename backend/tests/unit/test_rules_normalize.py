"""Number and date normalization edge cases."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from qurylys.extraction.rules.normalize import (
    KK_MONTHS,
    RU_MONTHS,
    format_decimal,
    parse_amount,
    parse_date,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 250 000,00", "1250000.00"),
        ("1 250 000,00", "1250000.00"),
        ("1 250 000", "1250000"),
        ("1,250,000.50", "1250000.50"),
        ("1.250.000,5", "1250000.5"),
        ("1 250 000.00", "1250000.00"),
        ("1250000", "1250000"),
        ("0,5", "0.5"),
        ("12.5", "12.5"),
        ("1.250", "1250"),
        ("1,500", "1500"),
        ("3 480 500,50", "3480500.50"),
        ("1'250'000.50", "1250000.50"),
        ("1\n250\n000,50", "1250000.50"),
        ("1 250 000 , 50", "1250000.50"),
        ("1.250.000", "1250000"),
    ],
)
def test_parse_amount(raw: str, expected: str) -> None:
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc",
        "12a",
        ",5",
        "-100",
        "1 2 x",
        "1,2,3",
        "1,,250",
        "1,23.45",
        "12 34",
        "1 23 456",
        "1234 567",
        "1.2345",
        "1,234,56",
        "1.23.456",
        "1'23'456",
        "1,234 567.89",
        "1,234.5 6",
        "12,",
        "12.",
    ],
)
def test_parse_amount_rejects(raw: str) -> None:
    assert parse_amount(raw) is None


def test_parse_amount_keeps_decimal_exact() -> None:
    assert parse_amount("0,1") + parse_amount("0,2") == Decimal("0.3")  # type: ignore[operator]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("1250000"), "1250000.00"),
        (Decimal("1250000.5"), "1250000.50"),
        (Decimal("0.125"), "0.125"),
        (Decimal("1E+3"), "1000.00"),
    ],
)
def test_format_decimal(value: Decimal, text: str) -> None:
    assert format_decimal(value) == text


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("15.03.2025", "2025-03-15"),
        ("1.3.2025", "2025-03-01"),
        ("«15» марта 2025 г.", "2025-03-15"),
        ('"5" января 2026 года', "2026-01-05"),
        ("15 марта 2025г.", "2025-03-15"),
        ("15 наурыз 2025 ж.", "2025-03-15"),
        ("2025 жылғы «15» қыркүйек", "2025-09-15"),
        ("2025 жылғы 1 қаңтар", "2025-01-01"),
        ("от 15.03.2025 г.", "2025-03-15"),
    ],
)
def test_parse_date(text: str, iso: str) -> None:
    assert parse_date(text) == date.fromisoformat(iso)


@pytest.mark.parametrize("text", ["31.02.2025", "32.01.2025", "15.13.2025", "15 мартобря 2025", ""])
def test_parse_date_invalid(text: str) -> None:
    assert parse_date(text) is None


def test_invalid_date_skipped_for_next_valid() -> None:
    assert parse_date("31.02.2025 и затем 01.03.2025") == date(2025, 3, 1)


@pytest.mark.parametrize(("table"), [RU_MONTHS, KK_MONTHS])
def test_all_months_parse(table: dict[str, int]) -> None:
    assert sorted(table.values()) == list(range(1, 13))
    for name, num in table.items():
        assert parse_date(f"«10» {name} 2025 г.") == date(2025, num, 10)
