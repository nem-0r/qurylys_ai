"""Tolerant keyword matching (folding, look-alikes, OCR damage, joins): positives and negatives.

All strings are synthetic. A tolerant reading must (1) never change a stored raw value or
evidence offsets, (2) carry ``match:folded`` / ``match:fuzzy``, (3) never beat an exact reading
and (4) not fire on near-miss words.
"""

from __future__ import annotations

from typing import Any

import pytest

from qurylys.core.textnorm import (
    FLAG_FOLDED,
    FLAG_FUZZY,
    build_view,
    fold_key,
    homoglyph_key,
    ocr_key,
)
from qurylys.document_processing.pdf import TextBlock, TextLine, TextSpan
from qurylys.document_processing.tables.units import normalize_unit, normalize_unit_ex
from qurylys.document_processing.tables.vocab import (
    classify_label,
    classify_label_ex,
    header_role,
    header_role_ex,
    is_section_label_ex,
)
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.rules.contract import ROLES, extract_contract_fields
from qurylys.extraction.rules.text import PageText
from qurylys.extraction.rules.textnorm import CONTRACT_VOCAB, page_view
from qurylys.packages.classifier import classify


def page_of(*lines: str) -> PageText:
    """PageText from plain lines; each line is one span at y = 10 * index."""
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


def match_flags(f: ExtractedField) -> set[str]:
    return {x for x in f.flags if x.startswith("match:")}


# ------------------------------------------------------------------------------ folding keys


def test_keys_are_length_preserving_and_fold_matching_only() -> None:
    s = "Тапсырыс БЕРУШІ Ә ғ қ ң ө ұ ү һ і ﬁ №"
    assert len(fold_key(s)) == len(s) and len(ocr_key(s)) == len(s)
    assert fold_key("Қазақстан") == fold_key("Казакстан") == "казакстан"
    assert fold_key("беруші") == fold_key("берушы") == fold_key("берусі".replace("с", "ш"))
    assert homoglyph_key("TOO") == "тоо" and homoglyph_key("Қ") == "қ"  # Kazakh letters kept
    assert ocr_key("3аказчик") == fold_key("заказчик")


def test_view_maps_back_to_the_original_text() -> None:
    text = "Подряд-\nчик: ТОО «Альфа»"
    view = build_view(text, CONTRACT_VOCAB, "folded")
    assert view.text == "Подрядчик: ТОО «Альфа»" and view.changed
    s = view.text.index("Подрядчик")
    assert view.original_text(s, s + len("Подрядчик")) == "Подряд-\nчик"
    a = view.text.index("Альфа")
    assert view.original_text(a, a + 5) == "Альфа"  # untouched text keeps exact offsets


def test_letter_spaced_and_short_runs() -> None:
    assert build_view("З а к а з ч и к: ТОО «А»", CONTRACT_VOCAB, "folded").text.startswith(
        "Заказчик:"
    )
    # three single letters are not a letter-spaced word (initials, enumerations)
    assert not build_view("а б в, и т.д.", CONTRACT_VOCAB, "folded").changed


def test_exact_text_is_left_alone() -> None:
    for t in ("Заказчик: ТОО «А»", "Тапсырыс беруші: ЖШС «А»", "Договор № 5 от 01.02.2025"):
        assert not build_view(t, CONTRACT_VOCAB, "fuzzy").changed


def test_vocabulary_covers_every_role_word_of_the_rules() -> None:
    words = {w for kw in CONTRACT_VOCAB.keywords for w in kw.words}
    for pattern, _ in ROLES.values():
        for alt in pattern.split("|"):
            for part in alt.split(r"\s+"):
                assert part in words or part == "бас", part


# ------------------------------------------------------------------------------ contract


@pytest.mark.parametrize(
    ("lines", "customer", "contractor", "flag"),
    [
        # exact stays exact (no flag)
        (("Заказчик: ТОО «Альфа»", "Подрядчик: ТОО «Бета»"), "Альфа", "Бета", None),
        # Latin look-alike letters inside Cyrillic keywords and in the legal form
        (("Зaкaзчик: ТОО «Альфа»", "Пoдрядчик: TOO «Бета»"), "Альфа", "Бета", FLAG_FOLDED),
        # Kazakh text typed with Russian letters
        (
            ("Тапсырыс беруши: ЖШС «Альфа»", "Мердигер: ЖШС «Бета»"),
            "Альфа",
            "Бета",
            FLAG_FOLDED,
        ),
        # hyphenated line break and letter-spaced label
        (
            ("Подряд-", "чик: ТОО «Бета»", "З а к а з ч и к: ТОО «Альфа»"),
            "Альфа",
            "Бета",
            FLAG_FOLDED,
        ),
        # OCR: one letter wrong in a 6+ letter keyword, anchored by the colon
        (("Заказчек: ТОО «Альфа»", "Подрядчик: ТОО «Бета»"), "Альфа", "Бета", FLAG_FUZZY),
        (("Тапсырыс беруші: ЖШС «Альфа»", "Мерд1гер: ЖШС «Бета»"), "Альфа", "Бета", FLAG_FUZZY),
        # mixed RU/KK document
        (("Заказчик: ТОО «Альфа»", "Орындаушы: ЖШС «Бета»"), "Альфа", "Бета", None),
    ],
)
def test_party_roles(
    lines: tuple[str, ...], customer: str, contractor: str, flag: str | None
) -> None:
    got = extract(*lines)
    assert got["customer"].status is FieldStatus.FOUND
    assert got["contractor"].status is FieldStatus.FOUND
    assert got["customer"].normalized_value["name"] == customer  # type: ignore[index]
    assert got["contractor"].normalized_value["name"] == contractor  # type: ignore[index]
    flags = match_flags(got["customer"]) | match_flags(got["contractor"])
    assert (flags == {flag}) if flag else not flags


def test_tolerant_values_and_evidence_come_from_the_original_text() -> None:
    page = page_of("Зaкaзчик: ТОО «Қазақ-Альфа»")  # Latin 'a' twice in the role word
    got = {f.field_name: f for f in extract_contract_fields([page])}
    f = got["customer"]
    assert f.raw_value == "ТОО «Қазақ-Альфа»"
    assert f.normalized_value == {"legal_form": "ТОО", "name": "Қазақ-Альфа"}
    ev = f.evidence
    assert ev is not None
    assert page.text[ev.char_start : ev.char_end] == ev.text_span == f.raw_value
    assert match_flags(f) == {FLAG_FOLDED}


def test_damaged_legal_form_is_restored_but_the_name_is_not_rewritten() -> None:
    f = extract("Заказчик: TOO «Mеталл-Cтрой»")["customer"]  # Latin letters in the name stay
    assert f.normalized_value == {"legal_form": "ТОО", "name": "Mеталл-Cтрой"}
    assert f.raw_value == "TOO «Mеталл-Cтрой»"


@pytest.mark.parametrize(
    ("line", "number", "flag"),
    [
        ("Договор № 12 от 01.02.2025", "12", None),
        ("Дoгoвор № 12 от 01.02.2025", "12", FLAG_FOLDED),  # Latin o
        ("Д о г о в о р № 12", "12", FLAG_FOLDED),
        ("Договр № 12 от 01.02.2025", "12", FLAG_FUZZY),  # lost letter
        ("Шарт № 5/ҚҰР", "5/ҚҰР", None),
        ("Контракт № 77-А от 01.02.2025", "77-А", None),
    ],
)
def test_contract_number(line: str, number: str, flag: str | None) -> None:
    f = extract(line)["contract_number"]
    assert f.status is FieldStatus.FOUND and f.normalized_value == number
    assert (match_flags(f) == {flag}) if flag else not match_flags(f)


def test_identifier_is_never_rewritten_by_the_tolerant_pass() -> None:
    f = extract("Дoгoвор № 15/CMP-2025")["contract_number"]  # Latin CMP stays as written
    assert f.raw_value == "15/CMP-2025"
    assert "homoglyph_suspected" in f.flags and FLAG_FOLDED in f.flags


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (("Срок выполнения работ: 30 дней",), {"kind": "duration", "amount": 30, "unit": "day"}),
        (
            ("Срок выполненя работ: 90 (девяносто) календарных дней",),
            {"kind": "duration", "amount": 90, "unit": "calendar_day"},
        ),
        (
            ("Срок выполнения работ: 45 рабoчих дней",),
            {"kind": "duration", "amount": 45, "unit": "working_day"},
        ),
        (
            ("Орындау мерзімі: 60 жумыс күні",),  # ұ typed as у
            {"kind": "duration", "amount": 60, "unit": "working_day"},
        ),
        (
            ("Орындау мерзimi: 20 кунтiзбелiк кун",),  # Latin i everywhere
            {"kind": "duration", "amount": 20, "unit": "calendar_day"},
        ),
        (
            ("Срок выполнения работ: до 15 нoября 2025 г.",),
            {"kind": "date", "date": "2025-11-15"},
        ),
        (
            ("Жұмыстарды орындау мерзімі: 2025 жылғы «20» желтоксан",),
            {"kind": "date", "date": "2025-12-20"},
        ),
    ],
)
def test_deadline_tolerant(lines: tuple[str, ...], expected: dict[str, Any]) -> None:
    f = extract(*lines)["completion_deadline"]
    assert f.status is FieldStatus.FOUND and f.normalized_value == expected
    if f.flags:
        assert match_flags(f) <= {FLAG_FOLDED, FLAG_FUZZY}


def test_amount_label_damage() -> None:
    f = extract("Cтоимость работ составляет 1 250 000,00 тенге")["total_amount"]  # Latin C
    assert f.status is FieldStatus.FOUND and f.normalized_value == "1250000.00"
    assert match_flags(f) == {FLAG_FOLDED}
    g = extract("Жалпы сомасы 2 500 000 теңге")["total_amount"]
    assert g.status is FieldStatus.FOUND and not match_flags(g)


def test_exact_priority_when_both_readings_exist() -> None:
    f = extract("Заказчик: ТОО «Альфа»", "Зaкaзчик: ТОО «Гамма»")["customer"]
    assert f.normalized_value["name"] == "Альфа"  # type: ignore[index]
    assert not match_flags(f)


# ------------------------------------------------------------------------------ negatives


@pytest.mark.parametrize(
    "line",
    [
        "Заказ: ТОО «Альфа»",  # 'заказ' is not 'Заказчик'
        "Мера: ТОО «Альфа»",  # 'мера' is not 'Мердігер'
        "Подряд: ТОО «Альфа»",
        "Исполнил: ТОО «Альфа»",  # near 'исполнитель' but a different word, too short a stem
        "Заказать: ТОО «Альфа»",
        "Поставка: ТОО «Альфа»",
        "Договорённость: ТОО «Альфа»",
    ],
)
def test_near_miss_words_do_not_become_roles(line: str) -> None:
    got = extract(line)
    assert got["customer"].status is FieldStatus.NOT_FOUND
    assert got["contractor"].status is FieldStatus.NOT_FOUND


def test_fuzzy_needs_an_anchor() -> None:
    # 'Заказчек' in running text (no colon, no quotes, no definition): not repaired
    assert not build_view("указанный заказчек оплатил", CONTRACT_VOCAB, "fuzzy").changed
    assert build_view("Заказчек: ТОО", CONTRACT_VOCAB, "fuzzy").changed


def test_short_words_are_never_fuzzy() -> None:
    # 'шарт' / 'срок' have fewer than 6 letters: only exact or folded readings exist
    assert not build_view("Шрт № 5 от 01.02.2025", CONTRACT_VOCAB, "fuzzy").changed
    assert not build_view("Срк выполнения: 5 дней", CONTRACT_VOCAB, "fuzzy").changed


def test_no_fields_from_unrelated_text() -> None:
    got = extract("Заказ № 5 принят", "Итог дня", "Мера пресечения не избрана")
    assert all(f.status is FieldStatus.NOT_FOUND for f in got.values())


def test_page_view_is_none_for_clean_pages() -> None:
    assert page_view(page_of("Заказчик: ТОО «Альфа»"), "fuzzy") is None


# ------------------------------------------------------------------------------ BoQ headers


@pytest.mark.parametrize(
    ("header", "role", "flag"),
    [
        ("Наименование работ", "description", None),
        ("Атауы", "description", None),
        ("Кол-во", "quantity", None),
        ("Саны", "quantity", None),
        ("Ед. изм.", "unit", None),
        ("Единицы измерения", "unit", None),
        ("Өлш. бірл.", "unit", None),
        ("Цена за единицу, тенге", "unit_price", None),
        ("Бағасы", "unit_price", None),
        ("Стоимость, тенге", "line_total", None),
        # tolerant readings
        ("Кoличество", "quantity", FLAG_FOLDED),  # Latin o
        ("Eдиница измерения", "unit", FLAG_FOLDED),  # Latin E
        ("Бaғaсы", "unit_price", FLAG_FOLDED),  # Latin a
        ("Cтоимocть", "line_total", FLAG_FOLDED),
        ("Колчество", "quantity", FLAG_FUZZY),
        ("Наименоваиие", "description", FLAG_FUZZY),
        ("Стоимocть, тенге", "line_total", FLAG_FOLDED),
        ("Жалпы құны", "line_total", None),
        ("Жалпы куны", "line_total", FLAG_FOLDED),  # ұ typed as у
    ],
)
def test_header_roles_tolerant(header: str, role: str, flag: str | None) -> None:
    assert header_role_ex(header) == (role, flag)
    assert header_role(header) == role


@pytest.mark.parametrize(
    "header", ["Итог", "Заказ", "Объект", "Мера", "Номенклатура", "Описок", "12 345", "Стоим"]
)
def test_header_near_misses_have_no_role(header: str) -> None:
    role, flag = header_role_ex(header)
    assert flag is None and role in {None, "quantity", "line_total"}  # exact readings only
    assert header_role_ex("Итог")[0] is None and header_role_ex("Мера")[0] is None


def test_truncated_stem_is_not_edit_distance_matched() -> None:
    assert header_role_ex("норматива, код") == (None, None)


# ------------------------------------------------------------------------------ labels, units


@pytest.mark.parametrize(
    ("label", "kind", "flag"),
    [
        ("Итого по разделу 1", "subtotal", None),
        ("ИТОГО", "total", None),
        ("Итoго", "total", FLAG_FOLDED),
        ("И т о г о", "total", FLAG_FOLDED),
        ("Всегo по смете", "total", FLAG_FOLDED),
        ("Барлыгы", "total", FLAG_FOLDED),
        ("HДС 12%", "vat", FLAG_FOLDED),
    ],
)
def test_classify_label_tolerant(label: str, kind: str, flag: str | None) -> None:
    assert classify_label_ex(label) == (kind, flag)


@pytest.mark.parametrize("label", ["Итог недели", "Всеобщий", "Мера", "Ведомость"])
def test_classify_label_near_misses(label: str) -> None:
    assert classify_label_ex(label) == (None, None)
    assert classify_label(label) is None


def test_section_label_tolerant() -> None:
    assert is_section_label_ex("Раздел 1. Земляные работы") == (True, None)
    assert is_section_label_ex("Р а з д е л 2") == (True, FLAG_FOLDED)
    assert is_section_label_ex("Разделка туши") == (False, None)


@pytest.mark.parametrize(
    ("raw", "code", "flag"),
    [
        ("м3", "м3", None),
        ("шт", "шт", None),
        ("m3", "м3", FLAG_FOLDED),  # Latin m
        ("100 m2", "100 м2", FLAG_FOLDED),
        ("т", "т", None),
        ("t", "т", FLAG_FOLDED),
        ("шаршы м", "м2", None),
        ("шаршы м".replace("ы", "ы"), "м2", None),
        ("кoмпл", "компл", FLAG_FOLDED),
        ("жуп", "пара", FLAG_FOLDED),  # ұ typed as у
    ],
)
def test_unit_tolerant(raw: str, code: str, flag: str | None) -> None:
    assert normalize_unit_ex(raw) == (code, flag)
    assert normalize_unit(raw) == code


@pytest.mark.parametrize("raw", ["мм", "мх", "xyz", "пол", "а", ""])
def test_unknown_units_stay_unknown(raw: str) -> None:
    assert normalize_unit_ex(raw) == (None, None)


# ------------------------------------------------------------------------------ classifier


def _block(text: str) -> dict[str, Any]:
    return {
        "page_no": 1,
        "text": text,
        "bbox": [1, 2, 10, 20],
        "page_width": 600,
        "page_height": 800,
    }


@pytest.mark.parametrize(
    ("title", "kind", "match"),
    [
        ("Договор №1", "contract", None),
        ("Дoгoвор №1", "contract", FLAG_FOLDED),
        ("Д О Г О В О Р подряда", "contract", FLAG_FOLDED),
        ("Ведомoсть объемов работ", "boq", FLAG_FOLDED),
        ("Ведомость oбъемов работ", "boq", FLAG_FOLDED),
        ("Спецификaция", "specification", FLAG_FOLDED),
    ],
)
def test_classifier_titles_tolerant(title: str, kind: str, match: str | None) -> None:
    got = classify([_block(title)], "")
    assert got["classification"] == kind
    assert got["evidence"][0].get("match") == match
    assert got["evidence"][0]["text"] == title  # the original line, never the repaired one


@pytest.mark.parametrize(
    "title", ["Договоренности нет", "Ведомственный приказ", "Оговорка", "Мера"]
)
def test_classifier_near_misses_stay_unknown(title: str) -> None:
    assert classify([_block(title)], "")["classification"] == "unknown"


# ------------------------------------------------------------------------------ amount words


@pytest.mark.parametrize(
    ("words", "value"),
    [
        ("три миллиона четыреста восемьдесят тысяч пятьсот тенге", 3_480_500),
        ("один миллион двести пятьдесят тысяч тенге ноль тиын", 1_250_000),
        ("сто двадцать три", 123),
        ("үш миллион төрт жүз сексен мың бес жүз теңге", 3_480_500),
        ("екі жүз елу мың теңге", 250_000),
        ("девятьсот девяносто девять", 999),
    ],
)
def test_number_words(words: str, value: int) -> None:
    from qurylys.extraction.rules.numwords import words_to_int

    assert words_to_int(words) == value


@pytest.mark.parametrize("words", ["", "тенге", "три кролика", "договор"])
def test_unparseable_number_words_are_none(words: str) -> None:
    from qurylys.extraction.rules.numwords import words_to_int

    assert words_to_int(words) is None


def test_amount_words_agree_no_flag() -> None:
    f = extract(
        "Общая стоимость 3 480 500,50 (три миллиона четыреста восемьдесят тысяч "
        "пятьсот) тенге 50 тиын"
    )["total_amount"]
    assert f.normalized_value == "3480500.50" and "amount_words_mismatch" not in f.flags


@pytest.mark.parametrize(
    "line",
    [
        "Общая стоимость 3 480 (три миллиона четыреста восемьдесят тысяч пятьсот) тенге",
        "Жалпы сомасы 3 480 (үш миллион төрт жүз сексен мың бес жүз) теңге",
    ],
)
def test_amount_words_mismatch_keeps_value_and_flags(line: str) -> None:
    f = extract(line)["total_amount"]
    assert f.status is FieldStatus.FOUND and f.normalized_value == "3480.00"
    assert {"amount_words_mismatch", "needs_review"} <= set(f.flags)


def test_amount_without_words_is_not_flagged() -> None:
    assert (
        "amount_words_mismatch" not in extract("Общая стоимость 1 000 тенге")["total_amount"].flags
    )


# ------------------------------------------------------------------------------ KK deadline unit


@pytest.mark.parametrize(
    "line",
    [
        "Орындау мерзімі: 30 (отыз) кунтiзбелiк кун",
        "Орындау мерзімі: 30 (отыз) күнтізбелік кун",
        "Орындау мерзімі: 30 (отыз) кунтізбелік күн",
        "Орындау мерзімі: 30 (отыз) күнтізбел1к күн",
        "Орындау мерзімі: 30 (отыз) кУнтізбелік күн",
    ],
)
def test_damaged_calendar_qualifier_never_degrades_to_plain_day(line: str) -> None:
    f = extract(line)["completion_deadline"]
    assert f.status is FieldStatus.FOUND
    assert f.normalized_value == {"kind": "duration", "amount": 30, "unit": "calendar_day"}


def test_tolerant_party_name_keeps_original_hyphenation_cleanly() -> None:
    f = extract("Зaкaзчик: ТОО «Жилищно-", "коммунальное хозяйство»")["customer"]
    assert f.status is FieldStatus.FOUND
    assert f.normalized_value["name"] == "Жилищно-коммунальное хозяйство"  # type: ignore[index]
