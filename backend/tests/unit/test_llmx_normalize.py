"""llmx-v2 deterministic post-normalization: same lexicon as the rules, no invention."""

from __future__ import annotations

import pytest
from test_llmx_stage import page_of

from qurylys.extraction.llm.locate import InvalidValue, resolve
from qurylys.extraction.llm.normalize import prenormalize


@pytest.mark.parametrize(
    ("vtype", "raw", "expected"),
    [
        ("date", "15.03.2025", "2025-03-15"),
        ("date", "5.3.2025", "2025-03-05"),
        ("date", "«15» марта 2025 г.", "2025-03-15"),
        ("date", "15 марта 2025 года", "2025-03-15"),
        ("date", "2025 жылғы 3 қазан", "2025-10-03"),
        ("date", "2025-03-15", "2025-03-15"),
        ("currency", "тенге", "KZT"),
        ("currency", "теңге", "KZT"),
        ("currency", "тг.", "KZT"),
        ("currency", "₸", "KZT"),
        ("currency", "долларов", "USD"),
        ("currency", "kzt", "KZT"),
        ("deadline", "до 31.12.2025 г.", "2025-12-31"),
        ("deadline", "не позднее «1» марта 2025 г.", "2025-03-01"),
        ("deadline", "2026 жылғы 20 маусымға дейін", "2026-06-20"),
        ("deadline", "90 calendar day", "90 calendar day"),
        ("decimal", "1 250 000,50 тенге", "1250000.50"),
        ("decimal", "18,6 млн", "18600000.00"),
        ("decimal", "1250000.50", "1250000.50"),
    ],
)
def test_rewrites_known_surface_forms(vtype: str, raw: str, expected: str) -> None:
    assert prenormalize(vtype, raw) == expected


@pytest.mark.parametrize(
    ("vtype", "raw"),
    [
        ("date", "2025-03-00"),  # invalid calendar dates are never repaired
        ("date", "31.02.2025"),
        ("date", "в марте"),
        ("deadline", "до 31.02.2025"),
        ("deadline", "примерно осенью"),
        ("currency", "бонусы"),
        ("decimal", "12 трлн"),  # unsupported magnitude: rejected downstream, not guessed
        ("decimal", "много"),
        ("decimal", "1,2,3"),
        ("decimal", "1,,250"),
        ("decimal", "1,23.45"),
        ("decimal", "12 34"),
        ("party", "ТОО «Альфа»"),
    ],
)
def test_leaves_everything_else_untouched(vtype: str, raw: str) -> None:
    assert prenormalize(vtype, raw) == raw


@pytest.mark.parametrize(
    ("vtype", "raw", "reason"),
    [
        ("date", "2025-03-00", "not_iso_date"),
        ("date", "31.02.2025", "not_iso_date"),
        ("deadline", "до 31.02.2025 г.", "unparseable_deadline"),
        ("currency", "бонусы", "not_iso_currency"),
        ("decimal", "12 трлн", "not_plain_decimal"),
    ],
)
def test_invalid_values_still_rejected_after_normalization(
    vtype: str, raw: str, reason: str
) -> None:
    with pytest.raises(InvalidValue, match=reason):
        resolve("f", vtype, prenormalize(vtype, raw), [page_of("x")])


def test_normalized_date_is_located_by_its_text_form() -> None:
    page = page_of("Договор от 15.03.2025")
    r = resolve("contract_date", "date", prenormalize("date", "15.03.2025"), [page])
    assert r.parsed.normalized == "2025-03-15"
    assert r.span is not None
    assert r.span.text == "15.03.2025"


def test_million_amount_is_located_by_the_scaled_token() -> None:
    page = page_of("Стоимость 18,6 млн тенге")
    r = resolve("total_amount", "decimal", prenormalize("decimal", "18,6 млн"), [page])
    assert r.parsed.normalized == "18600000.00"
    assert r.span is not None
