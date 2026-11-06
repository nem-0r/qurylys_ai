"""Exact numeric grounding: signed values must not silently reverse a tool result."""

from decimal import localcontext

import pytest

from qurylys.agents.grounding import numbers_in, strip_refs, ungrounded_numbers


@pytest.mark.parametrize("minus", ["-", "−"])
@pytest.mark.parametrize("spacing", ["", " "])
def test_negative_tool_value_is_not_support_for_a_positive_answer(minus: str, spacing: str) -> None:
    source = f'{{"difference":"{minus}{spacing}30000.00"}}'
    assert numbers_in(source) == {"-30000"}
    assert ungrounded_numbers("Разница 30 000,00", [source]) == ["30000"]
    assert ungrounded_numbers(f"Разница {minus}{spacing}30 000,00", [source]) == []
    assert ungrounded_numbers(f"Разница {minus}{spacing}30 000,00", ['{"difference":"30000"}']) == [
        "-30000"
    ]


def test_positive_signs_and_signed_zero_are_canonical() -> None:
    assert numbers_in("Сумма +30 000,00") == {"30000"}
    assert ungrounded_numbers("Сумма +30000", ['{"computed_total":"30000.00"}']) == []
    assert numbers_in("-0.00 +0,0 −0") == {"0"}


@pytest.mark.parametrize("text", ["2026-03-15", "10-20", "10 -20", "10 - 20", "10−20"])
def test_date_and_range_separators_do_not_become_negative_claims(text: str) -> None:
    assert all(not value.startswith("-") for value in numbers_in(text))
    if text.startswith("2026"):
        assert numbers_in(text) == {"2026", "3", "15"}
    else:
        assert numbers_in(text) == {"10", "20"}


def test_citation_and_uuid_identifiers_are_not_numeric_claims() -> None:
    assert ungrounded_numbers("Значение -300 [S12]", ['{"difference":"-300.00"}']) == []
    assert numbers_in(strip_refs("[S12]")) == set()
    assert numbers_in("01a1a30c-db08-7280-bc73-868792d7a4f2") == set()


def test_long_decimals_are_compared_exactly_without_context_rounding() -> None:
    left = "-123456789012345678901234567890.120000"
    right = "-123456789012345678901234567890.13"
    with localcontext() as context:
        context.prec = 6
        assert numbers_in(left) == {"-123456789012345678901234567890.12"}
        assert ungrounded_numbers(right, [left]) == [right]
