"""RD1: number grouping must never merge separate values; range checks before persistence."""

from __future__ import annotations

from decimal import Decimal

import pytest

from qurylys.document_processing.tables.numbers import fits_numeric, parse_number


@pytest.mark.parametrize("raw", ["10 20", "1 2 3", "4 274,388054 3 170", "5 6 7", "12 3456"])
def test_separate_numbers_are_never_merged(raw: str) -> None:
    p = parse_number(raw)
    assert p.value is None and p.multi_value and not p.empty


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("1 234", "1234"),
        ("1 234 567,50", "1234567.50"),
        ("12 345", "12345"),
        ("1 000", "1000"),
        ("123 456,789012", "123456.789012"),
        ("1 234\n567", "1234567"),
        ("(1 234,5)", "-1234.5"),
        ("-1 234", "-1234"),
        ("1 234 тенге", "1234"),
    ],
)
def test_valid_grouping_keeps_exact_digits(raw: str, value: str) -> None:
    p = parse_number(raw)
    assert p.value == Decimal(value) and not p.multi_value


@pytest.mark.parametrize("raw", ["1 23", "1234 567", "1 2345", "abc 123"])
def test_bad_grouping_is_not_a_number(raw: str) -> None:
    assert parse_number(raw).value is None


def test_text_is_not_multi_value() -> None:
    assert not parse_number("abc 123").multi_value


@pytest.mark.parametrize(
    ("value", "p", "s", "ok"),
    [
        ("99999999999999.999999", 20, 6, True),
        ("100000000000000", 20, 6, False),
        ("1.0000001", 20, 6, False),
        ("1.500000000", 20, 6, True),
        ("10000000000000000.0", 20, 4, False),
        ("9999999999999999.9999", 20, 4, True),
        ("0", 20, 4, True),
        ("0.0", 20, 4, True),
        ("NaN", 20, 4, False),
        ("Infinity", 20, 4, False),
        ("-99999999999999.999999", 20, 6, True),
        ("1E+20", 20, 6, False),
    ],
)
def test_fits_numeric(value: str, p: int, s: int, ok: bool) -> None:
    assert fits_numeric(Decimal(value), p, s) is ok


def test_extra_fraction_digits_are_in_range_but_not_exact() -> None:
    from qurylys.document_processing.tables.numbers import in_numeric_range

    v = Decimal("92.7030353")
    assert in_numeric_range(v, 20, 6) and not fits_numeric(v, 20, 6)
