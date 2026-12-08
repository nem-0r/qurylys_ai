"""glossary_normaliser_issues: glossary value terms vs the frozen normaliser (A6/A7).

Synthetic glossary rows only (no real documents)."""

from __future__ import annotations

from qurylys.research.invariants import (
    VALUE_CATEGORY_FIELDS,
    GlossaryFormView,
    glossary_normaliser_issues,
)


def _t(
    key: str, lang: str, std: str, var: str, category: str = "unit", status: str = "accepted"
) -> GlossaryFormView:
    return GlossaryFormView(key, lang, std, var, category, status)


CLEAN = [
    _t("unit_m3", "ru", "м3", "куб. м"),
    _t("unit_m3", "kk", "м3", "текше метр"),
    _t("unit_m2", "ru", "м2", "кв. м"),
    _t("unit_m2", "kk", "м2", "шаршы метр"),
    _t("unit_t", "ru", "т", "тонна"),
    _t("unit_t", "kk", "т", "тонна"),
    _t("unit_m", "ru", "м", "п. м"),
    _t("unit_m", "kk", "м", "қума метр"),
    _t("customer_role", "ru", "Заказчик", "Технический заказчик", "role_label"),
    _t("customer_role", "kk", "Тапсырыс беруші", "Техникалық тапсырыс беруші", "role_label"),
    _t("contract_title", "ru", "Договор", "Контракт", "document_label"),
    _t("deadline_label", "ru", "Срок выполнения работ", "Срок производства работ", "field_label"),
    _t("boq_title", "ru", "Ведомость объемов работ", "Дефектная ведомость", "boq_header"),
]


def test_default_value_category_is_unit_only() -> None:
    assert dict(VALUE_CATEGORY_FIELDS) == {"unit": "unit"}


def test_clean_glossary_has_no_issues() -> None:
    assert glossary_normaliser_issues(CLEAN) == []


def test_split_approved_equivalent_normalises_differently() -> None:
    issues = glossary_normaliser_issues([_t("unit_pcs", "ru", "шт", "штуч.")])
    assert issues == [
        "glossary/normaliser split: unit_pcs: approved equivalents normalise to different "
        "canonicals: unit='pcs' <- ru/standard 'шт'; unit='штуч.' <- ru/variant 'штуч.'"
    ]


def test_split_across_languages_of_one_concept() -> None:
    issues = glossary_normaliser_issues(
        [_t("unit_m3", "ru", "м3", "куб. м"), _t("unit_m3", "kk", "м3", "текше куб")]
    )
    assert len(issues) == 1
    assert issues[0].startswith("glossary/normaliser split: unit_m3:")
    assert "unit='текше куб' <- kk/variant 'текше куб'" in issues[0]
    assert "unit='m3' <- kk/standard 'м3', ru/standard 'м3', ru/variant 'куб. м'" in issues[0]


def test_merge_different_concepts_same_canonical() -> None:
    issues = glossary_normaliser_issues(
        [_t("unit_m", "ru", "м", "метр"), _t("unit_running_m", "ru", "пог. м", "п. м")]
    )
    assert issues == [
        "glossary/normaliser merge: unit='m': different concepts normalise to the same "
        "canonical: unit_m <- ru/standard 'м', ru/variant 'метр'; "
        "unit_running_m <- ru/standard 'пог. м', ru/variant 'п. м'"
    ]


def test_label_terms_are_never_normalised() -> None:
    calls: list[tuple[str, object]] = []

    def spy(field: str, raw: object) -> str | None:
        calls.append((field, raw))
        return "X"

    labels = [t for t in CLEAN if t.category != "unit"]
    assert glossary_normaliser_issues(labels, spy) == []
    assert calls == []
    # A label that would collide with a unit if it were normalised is still not checked.
    assert glossary_normaliser_issues([*CLEAN, _t("m_label", "ru", "м", "м3", "field_label")]) == []


def test_rejected_rows_are_skipped_candidates_checked() -> None:
    assert (
        glossary_normaliser_issues([_t("unit_pcs", "ru", "шт", "штуч.", status="rejected")]) == []
    )
    issues = glossary_normaliser_issues([_t("unit_pcs", "ru", "шт", "штуч.", status="candidate")])
    assert len(issues) == 1 and "split: unit_pcs" in issues[0]


def test_value_fields_maps_legal_forms_and_currency() -> None:
    terms = [
        _t("llp", "ru", "ТОО", "Товарищество с ограниченной ответственностью", "role_label"),
        _t("llp", "kk", "ЖШС", "жауапкершілігі шектеулі серіктестік", "role_label"),
        _t("kzt", "ru", "тенге", "тг", "field_label"),
        _t("kzt", "kk", "теңге", "₸", "field_label"),
    ]
    assert glossary_normaliser_issues(terms) == []  # not value terms without a mapping
    mapping = {"llp": "customer", "kzt": "currency"}
    assert glossary_normaliser_issues(terms, value_fields=mapping) == []
    bad = [*terms, _t("llp", "kk", "ЖШС", "жауапкершілігі шектеулі серіктестіктің", "role_label")]
    issues = glossary_normaliser_issues(bad, value_fields=mapping)
    assert len(issues) == 1
    assert issues[0].startswith("glossary/normaliser split: llp:")
    assert "customer='LLP|'" in issues[0]


def test_concept_key_mapping_wins_over_category() -> None:
    terms = [_t("unit_pcs", "ru", "шт", "штуч.")]
    # None marks the concept as a label even though its category is a value category.
    assert glossary_normaliser_issues(terms, value_fields={"unit_pcs": None}) == []
    # A concept entry overrides the category default field.
    issues = glossary_normaliser_issues(terms, value_fields={"unit_pcs": "description"})
    assert len(issues) == 1 and "description='шт'" in issues[0]


def test_unknown_field_and_empty_canonical_reported() -> None:
    issues = glossary_normaliser_issues(
        [_t("x", "ru", "a", "b", "field_label")], value_fields={"x": "no_such_field"}
    )
    assert issues == [
        "glossary/normaliser unknown field: x/ru maps to 'no_such_field', which is not a "
        "scored field"
    ]

    def none_for_variant(field: str, raw: object) -> str | None:
        return None if raw == "b" else "A"

    issues = glossary_normaliser_issues([_t("u", "ru", "a", "b")], none_for_variant)
    assert issues == [
        "glossary/normaliser empty: u ru/variant 'b' normalises to nothing (field unit)"
    ]


def test_unparsed_date_form_reported() -> None:
    terms = [_t("start", "ru", "01.02.2025", "в начале года", "field_label")]
    issues = glossary_normaliser_issues(terms, value_fields={"start": "contract_date"})
    unparsed = [i for i in issues if "unparsed" in i]
    assert unparsed == [
        "glossary/normaliser unparsed: start ru/variant 'в начале года' is not parsed for "
        "field contract_date (parse_status 'unparsed')"
    ]
    assert any(i.startswith("glossary/normaliser split: start:") for i in issues)


def test_output_is_sorted_and_order_independent() -> None:
    terms = [
        *CLEAN,
        _t("unit_pcs", "ru", "шт", "штуч."),
        _t("unit_set", "ru", "компл", "к-т"),
        _t("unit_running_m", "ru", "пог. м", "п.м."),
    ]
    a = glossary_normaliser_issues(terms)
    b = glossary_normaliser_issues(list(reversed(terms)))
    assert a == b == sorted(a)
    assert len(a) == 3  # pcs split, set split, m merge
