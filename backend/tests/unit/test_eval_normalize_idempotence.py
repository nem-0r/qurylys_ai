"""Regression: normalize must be idempotent and accept structured party objects."""

import pytest

from qurylys.evaluation.normalize import FIELD_KINDS, normalize

SAMPLES: dict[str, list[object]] = {
    "customer": ["ТОО «Тест-Заказчик 1»", "«Бета» ЖШС", "АО Гамма", "Без формы"],
    "contractor": ["АҚ «Тест Монтаж»", {"legal_form": "ЖШС", "name": "Демо Құрылыс"}],
    "contract_date": ["15.03.2025", "«15» марта 2025 г."],
    "total_amount": ["1 250 000,00", 1250000.5],
    "currency": ["тенге", "KZT"],
    "unit": ["м3", "текше метр"],
}


@pytest.mark.parametrize(("field", "raw"), [(f, v) for f, vs in SAMPLES.items() for v in vs])
def test_normalize_is_idempotent(field: str, raw: object) -> None:
    assert field in FIELD_KINDS
    once = normalize(field, raw)
    assert once is not None
    assert normalize(field, once) == once


def test_structured_party_equals_surface_form() -> None:
    assert normalize("customer", {"legal_form": "ЖШС", "name": "Демо Құрылыс"}) == normalize(
        "customer", "ЖШС «Демо Құрылыс»"
    )


def test_legal_form_equivalence_too_ru_kk() -> None:
    assert normalize("customer", "ТОО «Альфа»") == normalize("customer", "«Альфа» ЖШС")
