"""Grounding 1.2.0: accepted forms ground a gold value in a translated condition text, but the
canonical value itself must still be found in the source-language text. Synthetic only."""

import pytest

from qurylys.evaluation.grounding import (
    GROUNDING_VERSION,
    GroundingIndex,
    gold_condition_issues,
    grounded_with_forms,
)
from qurylys.evaluation.normalize import normalize

RU_TEXT = (
    "Договор № 7/25 от 4 сентября 2025 г. Заказчик: ГУ «Тестовый отдел строительства», "
    "Подрядчик: ТОО «Демо Монтаж». Срок выполнения работ: 4,5 месяцев."
)
KZ_TEXT = (
    "2025 жылғы 04 қыркүйектегі № 7/25 шарт. Тапсырыс беруші: «Сынақ құрылыс бөлімі» ММ, "
    "Мердігер: «Демо Монтаж» ЖШС. Жұмыстарды орындау мерзімі: 4,5 ай."
)
OTHER_TEXT = "Договор № 9/25. Заказчик: ГУ «Другой отдел». Срок: 6 месяцев."

CUSTOMER = normalize("customer", "ГУ «Тестовый отдел строительства»")
assert CUSTOMER is not None


def test_version_bumped() -> None:
    assert GROUNDING_VERSION == "1.2.0"


def test_translated_party_needs_an_accepted_form() -> None:
    kz = GroundingIndex(KZ_TEXT)
    assert not kz.is_grounded("customer", CUSTOMER)
    assert not grounded_with_forms(kz, "customer", CUSTOMER, ())
    for form in ("сынақ құрылыс бөлімі", "«Сынақ құрылыс бөлімі» ММ", "GU|Сынақ құрылыс бөлімі"):
        assert grounded_with_forms(kz, "customer", CUSTOMER, (form,)), form


def test_accepted_form_must_actually_occur() -> None:
    kz = GroundingIndex(KZ_TEXT)
    assert not grounded_with_forms(kz, "customer", CUSTOMER, ("басқа бөлім", "", "  "))


def test_printed_accepted_form_is_normalised_for_scanned_fields() -> None:
    kz = GroundingIndex(KZ_TEXT)
    gold = "DUR:4.5:M:unspecified"
    assert kz.is_grounded("completion_deadline", gold)
    assert kz.is_grounded("completion_deadline", "4,5 ай")  # printed form, normalised first
    assert not kz.is_grounded("completion_deadline", "DUR:5:M:unspecified")  # never rounded
    assert kz.is_grounded("contract_date", "2025-09-04")
    assert grounded_with_forms(kz, "contract_date", "2025-09-04", ())


def test_canonical_predictions_unchanged() -> None:
    ru = GroundingIndex(RU_TEXT)
    assert ru.is_grounded("customer", CUSTOMER)
    assert ru.is_grounded("contract_date", "2025-09-04")
    assert not ru.is_grounded("contract_date", "2025-09")  # a day date does not ground a month
    assert not ru.is_grounded("contract_date", "2025-09-05")
    assert ru.is_grounded("completion_deadline", "DUR:4.5:M:unspecified")
    assert not ru.is_grounded("customer", "GU|несуществующий отдел")


def test_invariant_accepts_accepted_form_in_translated_condition() -> None:
    texts = {"RU_STANDARD": RU_TEXT, "KZ_STANDARD": KZ_TEXT}
    assert (
        gold_condition_issues("customer", CUSTOMER, ["сынақ құрылыс бөлімі"], texts, "RU_STANDARD")
        == []
    )
    issues = gold_condition_issues("customer", CUSTOMER, [], texts, "RU_STANDARD")
    assert len(issues) == 1 and issues[0].startswith("KZ_STANDARD:")


def test_invariant_is_not_weakened_for_the_source_text() -> None:
    # the accepted form occurs in the source text, but the canonical value does not:
    # accepted forms are alternatives, not evidence that gold was read from the source
    texts = {"RU_STANDARD": OTHER_TEXT + " другой отдел", "KZ_STANDARD": KZ_TEXT}
    issues = gold_condition_issues(
        "customer", CUSTOMER, ["другой отдел", "сынақ құрылыс бөлімі"], texts, "RU_STANDARD"
    )
    assert len(issues) == 1 and issues[0].startswith("RU_STANDARD:")


def test_invariant_reports_missing_source_text() -> None:
    issues = gold_condition_issues(
        "customer", CUSTOMER, ["сынақ құрылыс бөлімі"], {"KZ_STANDARD": KZ_TEXT}, "RU_STANDARD"
    )
    assert any("source text missing" in i for i in issues)


@pytest.mark.parametrize(
    ("field", "gold"),
    [
        ("contract_date", "2025-09-04"),
        ("completion_deadline", "DUR:4.5:M:unspecified"),
        ("contract_number", "7/25"),
    ],
)
def test_invariant_holds_in_both_languages_without_forms(field: str, gold: str) -> None:
    texts = {"RU_STANDARD": RU_TEXT, "KZ_STANDARD": KZ_TEXT}
    assert gold_condition_issues(field, gold, [], texts, "RU_STANDARD") == []


def test_invariant_flags_changed_value_in_one_condition() -> None:
    texts = {"RU_STANDARD": RU_TEXT, "KZ_STANDARD": KZ_TEXT.replace("4,5 ай", "5 ай")}
    issues = gold_condition_issues(
        "completion_deadline", "DUR:4.5:M:unspecified", ["4,5 ай"], texts, "RU_STANDARD"
    )
    assert len(issues) == 1 and issues[0].startswith("KZ_STANDARD:")
