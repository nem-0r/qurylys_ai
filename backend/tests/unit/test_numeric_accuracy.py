"""Adversarial numeric answers must never earn credit by changing their value."""

import json
from decimal import localcontext

import pytest

from qurylys.evaluation.models import ContractGold, GoldValue
from qurylys.evaluation.normalize import normalize, parse_decimal
from qurylys.evaluation.scoring import parse_output, score_contract
from qurylys.research.prompts import build_output_schema


@pytest.mark.parametrize("precision", [6, 28, 60])
def test_canonical_decimal_retains_every_digit_under_any_context(precision):
    raw = "1160000.0000000000000000000001"
    with localcontext() as context:
        context.prec = precision
        assert parse_decimal(raw) == raw
        assert normalize("total_amount", raw) != normalize("total_amount", "1160000")
        assert parse_decimal("-0.00000000000000000000000000001") == (
            "-0.00000000000000000000000000001"
        )
        assert parse_decimal("10000000000000000000000000000000") == (
            "10000000000000000000000000000000"
        )


@pytest.mark.parametrize(
    ("prediction", "gold"),
    [
        ("1160000.0000000000000000000001", "1160000"),
        ("1.2.3", "123"),
        ("12,34,56", "123456"),
        ("1,,250", "1250"),
        ("1,23.45", "123.45"),
        ("12 34", "1234"),
    ],
)
def test_wrong_number_does_not_score_correct_even_when_both_surfaces_in_source(prediction, gold):
    call = parse_output(
        "contract", json.dumps({"total_amount": prediction}), build_output_schema()["contract"]
    )
    (unit,) = score_contract(
        ContractGold({"total_amount": GoldValue(gold)}),
        call,
        f"Цена {gold}; примечание {prediction}",
    ).units
    assert not unit.is_correct
    assert unit.error_category != "none"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 234 567,890", "1234567.89"),
        ("1,234,567.890", "1234567.89"),
        ("1.234.567,890", "1234567.89"),
        ("1’234’567.890", "1234567.89"),
        ("-1 234,500", "-1234.5"),
        ("1,250", "1.25"),  # research protocol: one comma is decimal
    ],
)
def test_supported_numeric_surfaces_keep_protocol_meaning(raw, expected):
    assert parse_decimal(raw) == expected
