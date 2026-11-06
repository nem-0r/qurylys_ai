"""RD2: contract rules for patterns seen in real public procurement contracts.

All texts here are INVENTED; they reproduce the layout of the real documents (preamble party
definitions with expanded legal forms, supplementary agreements, annex tables, line breaks per
word) without any real organisation, identifier or amount. Real documents are never committed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from qurylys.document_processing.pdf import TextBlock, TextLine, TextSpan
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.rules.contract import extract_contract_fields
from qurylys.extraction.rules.normalize import canonical_legal_form, clean_org_name
from qurylys.extraction.rules.text import PageText

FIXTURES = Path(__file__).resolve().parents[3] / "datasets/synthetic/real_patterns_contracts"
PAGE_SEP = "<<<PAGE>>>\n"


def pages_of(*pages: str) -> list[PageText]:
    """PageText per page; every text line is one span with its own bbox."""
    out: list[PageText] = []
    for n, chunk in enumerate(pages, 1):
        lines = chunk.rstrip("\n").split("\n")
        text_lines: list[TextLine] = []
        for i, t in enumerate(lines):
            bb = (0.0, 10.0 * i, 400.0, 10.0 * i + 9)
            span = TextSpan(span_id=f"s{i}", text=t, bbox=bb)
            text_lines.append(TextLine(line_id=f"l{i}", text=t, bbox=bb, spans=[span]))
        block = TextBlock(block_id="b", page_no=n, text=chunk,
                          bbox=(0, 0, 400, 10.0 * len(lines)), lines=text_lines)  # fmt: skip
        out.append(PageText.from_blocks(n, 595, 842, [block]))
    return out


def run(*pages: str) -> dict[str, ExtractedField]:
    return {f.field_name: f for f in extract_contract_fields(pages_of(*pages))}


def one(*lines: str) -> dict[str, ExtractedField]:
    return run("\n".join(lines))


def assert_located(field: ExtractedField, pages: list[PageText]) -> None:
    ev = field.evidence
    assert ev is not None, field.field_name
    page = next(p for p in pages if p.page_no == ev.page_no)
    assert page.text[ev.char_start : ev.char_end] == ev.text_span
    assert ev.text_span.strip()
    assert ev.bbox[2] > ev.bbox[0] and ev.bbox[3] > ev.bbox[1]


# ------------------------------------------------------------------ golden fixtures

EXPECTED: dict[str, Any] = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))
FIXTURE_NAMES = [k for k in EXPECTED if not k.startswith("_")]


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_real_pattern_fixture_goldens(name: str) -> None:
    pages = pages_of(*(FIXTURES / name).read_text(encoding="utf-8").split(PAGE_SEP))
    got = {f.field_name: f for f in extract_contract_fields(pages)}
    for field_name, exp in EXPECTED[name].items():
        f = got[field_name]
        if "not_found" in exp:
            assert f.status is FieldStatus.NOT_FOUND, field_name
            assert f.reason == exp["not_found"], field_name
            continue
        assert f.status is FieldStatus.FOUND, field_name
        assert f.normalized_value == exp["value"], field_name
        assert f.rule_id == exp["rule"], field_name
        assert list(f.flags) == exp.get("flags", []), field_name
        assert_located(f, pages)  # evidence always located


# ------------------------------------------------------------------ parties


def test_ip_without_quotes_and_per_word_line_breaks() -> None:
    got = one(
        "Государственное ",
        "учреждение ",
        '""Отдел ',
        "строительства, ",
        'района Альфа", ',
        "именуемый ",
        "(ое)(ая) ",
        "в",
        "дальнейшем ",
        "«Заказчик», от лица которого выступает Руководитель Тестов Т.Т., с одной стороны и ИП",
        "Тестова Д.С., именуемый(ое)(ая) в дальнейшем «Исполнитель», от лица которого выступает",
    )
    assert got["customer"].normalized_value == {
        "legal_form": "ГУ",
        "name": "Отдел строительства, района Альфа",
    }
    assert got["contractor"].normalized_value == {"legal_form": "ИП", "name": "Тестова Д.С."}


def test_nested_guillemets_with_dropped_closing_quote() -> None:
    got = one(
        "Государственное учреждение «Тестовый отдел», именуемый в дальнейшем «Заказчик», с одной",
        "стороны и Некоммерческое акционерное общество «Государственная корпорация «Тестовая",
        "корпорация», именуемый(ое)(ая) в дальнейшем «Исполнитель», с другой стороны",
    )
    assert got["contractor"].normalized_value == {
        "legal_form": "НАО",
        "name": "Государственная корпорация «Тестовая корпорация»",
    }


def test_rgp_on_phv_name_is_first_quoted_string_and_hyphen_wraps_are_joined() -> None:
    got = one(
        "Коммунальное государственное учреждение «Отдел архитектуры, жилищно-",
        "коммунального хозяйства акимата», именуемое в дальнейшем «Заказчик», от имени которого",
        "действует Руководитель Тестов, с одной стороны, и Республиканское государственное",
        "предприятие на праве хозяйственного ведения «Тестовая экспертиза» Комитета по делам",
        'строительства Министерства (РГП "Тест"), именуемое в дальнейшем «Исполнитель», с другой',
    )
    assert got["customer"].normalized_value == {
        "legal_form": "КГУ",
        "name": "Отдел архитектуры, жилищно-коммунального хозяйства акимата",
    }
    assert got["contractor"].normalized_value == {
        "legal_form": "РГП",
        "name": "Тестовая экспертиза",
    }


@pytest.mark.parametrize(
    ("role_ru", "role_kk"),
    [("Поставщик", "Өнім беруші"), ("Подрядчик", "Мердігер"), ("Исполнитель", "Орындаушы")],
)
def test_contractor_role_words(role_ru: str, role_kk: str) -> None:
    ru = one(
        'Государственное учреждение "Тест", именуемый в дальнейшем «Заказчик», с одной стороны и',
        f'Товарищество с ограниченной ответственностью "Бета", именуемый в дальнейшем «{role_ru}»,',
    )
    assert ru["contractor"].normalized_value == {"legal_form": "ТОО", "name": "Бета"}
    kk = one(
        'Бұдан әрі «Тапсырыс беруші» деп аталатын "Тест" мемлекеттік мекемесі, бір тараптан және',
        f'бұдан әрі «{role_kk}» деп аталатын "Бета" жауапкершілігі шектеулі серіктестігі, екінші',
        "тараптан, шарт жасасты",
    )
    assert kk["contractor"].normalized_value == {"legal_form": "ЖШС", "name": "Бета"}
    assert kk["customer"].normalized_value == {"legal_form": "ММ", "name": "Тест"}


def test_kk_name_then_abbreviated_form_and_utility_prefix() -> None:
    got = one(
        'Бұдан әрі «Тапсырыс беруші» деп аталатын "Тест аудандық бөлімі" ММ, Ереже негізінде,',
        "бір тараптан және бұдан әрі «Өнім беруші» деп аталатын, Жарғы негізінде әрекет ететін,",
        "Басшысы Тестов Т. тұлғасындағы «Бета» коммуналдық мемлекеттік мекемесі, екінші тараптан",
    )
    assert got["customer"].normalized_value == {"legal_form": "ММ", "name": "Тест аудандық бөлімі"}
    assert got["contractor"].normalized_value == {"legal_form": "КММ", "name": "Бета"}


def test_defined_role_with_unrecognised_party_form_is_not_guessed() -> None:
    got = one(
        'Государственное учреждение "Тест", именуемый в дальнейшем «Заказчик», с одной стороны и',
        "Компания Бета-Электро, именуемый в дальнейшем «Исполнитель», с другой стороны",
        "Исполнитель:",
        "Банк: «Тестовый банк» АО",
    )
    assert got["contractor"].status is FieldStatus.NOT_FOUND
    assert got["contractor"].reason == "party_form_not_recognized"


def test_requisites_organisation_must_follow_the_label_directly() -> None:
    got = one(
        "Поставщик:",
        "Адрес: г. Бета, ул. Тестовая 1",
        "Банк: «Тестовый банк» АО",
    )
    assert got["contractor"].status is FieldStatus.NOT_FOUND
    assert got["contractor"].reason == "role_not_defined"


def test_role_not_defined_reason() -> None:
    got = one("Текст без ролей и без организаций.")
    assert got["customer"].reason == "role_not_defined"


def test_subcontractor_is_not_the_contractor() -> None:
    got = one(
        'Товарищество с ограниченной ответственностью "Гамма", именуемый в дальнейшем',
        "«Субподрядчик», с другой стороны",
    )
    assert got["contractor"].status is FieldStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("raw", "abbr"),
    [
        ("Товарищество с ограниченной ответственностью", "ТОО"),
        ("Жауапкершілігі шектеулі серіктестігі", "ЖШС"),
        ("Республиканское государственное предприятие на праве хозяйственного ведения", "РГП"),
        ("Коммунальное  государственное\nказенное предприятие", "КГКП"),
        ("Индивидуальный предприниматель", "ИП"),
        ("мемлекеттік мекемесі", "ММ"),
        ("кгу", "КГУ"),
    ],
)
def test_canonical_legal_form(raw: str, abbr: str) -> None:
    assert canonical_legal_form(raw) == abbr


def test_clean_org_name_joins_hyphen_wraps_only() -> None:
    assert (
        clean_org_name("жилищно-\n коммунального  хозяйства,") == "жилищно-коммунального хозяйства"
    )
    assert clean_org_name("Алматы - Астана") == "Алматы - Астана"


# ------------------------------------------------------------------ contract number


def test_annex_reference_is_not_a_contract_number() -> None:
    got = one("3.1 Шарттың жалпы сомасы Шартқа № 1 қосымшамен анықталады")
    assert got["contract_number"].status is FieldStatus.NOT_FOUND
    assert got["contract_number"].reason == "no_contract_number_marker"


def test_empty_number_field_does_not_take_the_next_line() -> None:
    got = one("Электронный договор №", "Астана", "Текст")
    assert got["contract_number"].status is FieldStatus.NOT_FOUND


def test_header_number_beats_a_body_reference() -> None:
    got = run(
        "#ID90000009\n№888000000001/880001/00\nДоговор\nПриложение к Договору № 5 от даты\nтекст",
    )
    assert got["contract_number"].normalized_value == "888000000001/880001/00"
    assert got["contract_number"].rule_id == "contract_number.header.v1"


@pytest.mark.parametrize(
    "line",
    ["Договор о государственных закупках № 12/Д-5", "Мемлекеттік сатып алу туралы шарт № 12/Д-5"],
)
def test_title_number_formats(line: str) -> None:
    got = one(line, "г. Астана 15.03.2025")
    assert got["contract_number"].normalized_value == "12/Д-5"
    assert got["contract_number"].rule_id == "contract_number.v1"


def test_supplement_reports_base_number_ru_header() -> None:
    got = run(
        "#ID90000010\n№777000000001/770001/04\nДополнительное соглашение\n"
        "к договору о государственных закупках работ\n№ 777000000001/770001/00 от 2024-02-01\n"
        "Область"
    )
    cn = got["contract_number"]
    assert cn.normalized_value == "777000000001/770001/00"
    assert cn.flags == ("supplementary_agreement",)
    assert cn.rule_id == "contract_number.supplement_base.v1"


def test_supplement_reports_base_number_kk_electronic_contract() -> None:
    got = one(
        "жұмыс жобасы бойынша кешенді сараптама жүргізуге арналған 2026",
        "жылғы 04 қыркүйектегі № 555000000001/550001/00 электрондық шартқа",
        "№ 1 қосымша келісім",
        "Астана",
    )
    assert got["contract_number"].normalized_value == "555000000001/550001/00"
    assert "supplementary_agreement" in got["contract_number"].flags


def test_supplement_base_from_reference_when_heading_has_no_number() -> None:
    got = run(
        "#ID90000011\n№666000000001/660001/02\nДополнительное соглашение\n"
        "о внесении изменений\nОбласть\n"
        "в соответствии с Договором о государственных закупках работ № 31/Т от 2024-03-03\n"
        "(далее – Договор) стороны договорились"
    )
    assert got["contract_number"].normalized_value == "31/Т"
    assert got["contract_number"].rule_id == "contract_number.supplement_ref.v1"


def test_supplement_without_base_number_is_not_given_its_own_number() -> None:
    got = run(
        "#ID90000012\n№666000000009/660009/02\nДополнительное соглашение\nбез ссылки на договор\n"
    )
    cn = got["contract_number"]
    assert cn.status is FieldStatus.NOT_FOUND
    assert cn.reason == "supplement_base_number_not_found"


def test_body_mention_of_supplementary_agreement_does_not_make_a_supplement() -> None:
    filler = "\n".join(f"Пункт {i} текст" for i in range(60))
    got = run(
        f"#ID90000013\n№444000000001/440001/00\nДоговор\n{filler}\n"
        "Изменения оформляются Дополнительное соглашение к договору № 3"
    )
    assert got["contract_number"].normalized_value == "444000000001/440001/00"
    assert got["contract_number"].flags == ()


# ------------------------------------------------------------------ amount / currency


def test_table_header_label_is_not_an_amount() -> None:
    got = one("Общая", "сумма,", "включая", "НДС,", "теңге", "1", "2", "3", "004-011-431 : Работы")
    assert got["total_amount"].status is FieldStatus.NOT_FOUND
    assert got["total_amount"].reason == "table_header_label"
    # ... but the header still states the currency of the total column, located in the source.
    assert got["currency"].normalized_value == "KZT"
    assert got["currency"].rule_id == "currency.total_column.v1"


def test_guarantee_share_of_contract_sum_is_not_the_total() -> None:
    got = one("Обеспечение 3 % стоимость договора 37 500.02 тенге.")
    assert got["total_amount"].status is FieldStatus.NOT_FOUND
    assert got["total_amount"].reason == "percentage_of_amount"


def test_kk_guarantee_with_inflected_label_is_not_the_total() -> None:
    got = one("қамтамасыз етуді Шарттың сомасының үш пайызы 339 633 теңге мөлшерінде")
    assert got["total_amount"].status is FieldStatus.NOT_FOUND


def test_date_parts_and_identifiers_are_not_amounts() -> None:
    got = one(
        "Шарт бағасы Қазақстан Республикасы министрінің 2026 жылғы 10 сәуірдегі № 163 бұйрығымен",
        "Общая стоимость работ 004-011-431",
    )
    assert got["total_amount"].status is FieldStatus.NOT_FOUND


def test_a_stated_currency_beats_an_earlier_amount_without_currency() -> None:
    got = one(
        "Общая стоимость 500",
        "Общая сумма Договора составляет 1 250 000,50 (один миллион) тенге.",
    )
    assert got["total_amount"].normalized_value == "1250000.50"
    assert got["currency"].normalized_value == "KZT"


@pytest.mark.parametrize(
    ("tail", "code"),
    [("теңгені құрайды", "KZT"), ("тенге.", "KZT"), ("₸", "KZT"), ("KZT", "KZT"), ("тг.", "KZT")],
)
def test_currency_inflections_and_symbols(tail: str, code: str) -> None:
    got = one(f"Жалпы сомасы 1 000 000.00 {tail}")
    assert got["currency"].normalized_value == code
    assert_located(got["currency"], pages_of(f"Жалпы сомасы 1 000 000.00 {tail}"))


def test_currency_from_amount_words_when_no_unit_follows() -> None:
    got = one(
        "Шарттың жалпы сомасы 589 015.67 (бес жүз сексен тоғыз мың теңге алпыс жеті",
        "тиын) құрайды.",
    )
    assert got["total_amount"].normalized_value == "589015.67"
    assert got["currency"].rule_id == "currency.amount_words.v1"
    assert got["currency"].raw_value == "теңге"


def test_defined_price_clause() -> None:
    got = one(
        "оплатить Исполнителю 1278107.72 (один миллион двести семьдесят восемь тысяч тенге),",
        "в том числе НДС 16% (далее – Цена Договора).",
    )
    assert got["total_amount"].normalized_value == "1278107.72"
    assert got["total_amount"].rule_id == "total_amount.defined_as_price.v1"


def test_mixed_currencies_in_amount_words_are_not_guessed() -> None:
    got = one("Общая сумма договора 1 000.00 (одна тысяча тенге или доллар США) составляет")
    assert got["currency"].status is FieldStatus.NOT_FOUND


# ------------------------------------------------------------------ deadline


def test_deadline_by_reference_is_not_a_date() -> None:
    got = one("2.2. Срок выполнения работ: согласно Правил от 1 октября 2020 года №301.")
    assert got["completion_deadline"].status is FieldStatus.NOT_FOUND
    assert got["completion_deadline"].reason == "deadline_by_reference"


def test_regulation_date_after_the_label_is_not_a_deadline() -> None:
    got = one("орындау мерзімі жөніндегі 2020 жылғы 1 қазандағы № 301 бұйрығына талаптар")
    assert got["completion_deadline"].status is FieldStatus.NOT_FOUND


def test_year_adjective_is_not_a_duration() -> None:
    got = one("Срок выполнения работ 2026 года по графику")
    assert got["completion_deadline"].status is FieldStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (
            "Срок выполнения работ: в течение 90 календарных дней с даты подписания",
            {"kind": "duration", "amount": 90, "unit": "calendar_day"},
        ),
        (
            "Срок выполнения работ до 31.12.2026",
            {"kind": "date", "date": "2026-12-31"},
        ),
        (
            "Жұмыстарды орындау мерзімі: 60 жұмыс күні",
            {"kind": "duration", "amount": 60, "unit": "working_day"},
        ),
    ],
)
def test_explicit_label_deadlines(line: str, expected: dict[str, Any]) -> None:
    got = one(line)
    assert got["completion_deadline"].normalized_value == expected


def test_obligation_deadline_ignores_payment_clauses() -> None:
    got = one(
        "Заказчик обязан оплатить выполненные работы в срок не позднее 30 календарных дней",
        "Исполнитель обязан выполнить работы в срок не позднее 45 рабочих дней с даты начала",
    )
    assert got["completion_deadline"].normalized_value == {
        "kind": "duration",
        "amount": 45,
        "unit": "working_day",
    }


def _annex(*cells: str) -> str:
    header = ["Срок", "поставки", "по", "договору", "Места", "поставки", "1", "2", "3"]
    return "\n".join(["Приложение 1", *header, "Работа", "1", "100 000", *cells, "Область"])


def test_annex_year_only_cell_is_not_a_deadline() -> None:
    got = run(_annex("2026 год", "2026 год"))
    assert got["completion_deadline"].status is FieldStatus.NOT_FOUND


def test_annex_equal_ru_and_kk_cells_agree() -> None:
    got = run(_annex("7 месяцев", "7 месяцев"), _annex("7 ай", "7 ай"))
    assert got["completion_deadline"].normalized_value == {
        "kind": "duration",
        "amount": 7,
        "unit": "month",
    }


def test_annex_distinct_cells_are_ambiguous_not_guessed() -> None:
    got = run(_annex("7 месяцев", "До 31 декабря 2026 года"))
    cd = got["completion_deadline"]
    assert cd.status is FieldStatus.NOT_FOUND
    assert cd.reason == "ambiguous_annex_deadlines"


def test_annex_prose_duration_is_not_a_cell() -> None:
    got = run(_annex("Гарантия 12 месяцев на работы"))
    assert got["completion_deadline"].status is FieldStatus.NOT_FOUND


# ------------------------------------------------------------------ date guard


def test_legal_act_dates_are_not_the_contract_date() -> None:
    got = one(
        "Данный документ согласно пункту 1 статьи 7 ЗРК от 7 января 2003 года «Об электронном",
        "на основании Закона Республики Казахстан от 1 июля 2024 года «О государственных закупках»",
        "действующий на основании доверенности №2 от 05.01.2026 года",
    )
    assert got["contract_date"].status is FieldStatus.NOT_FOUND


def test_signing_date_with_city_is_still_found() -> None:
    got = one("Договор № 5", "г. Астана 15.03.2025")
    assert got["contract_date"].normalized_value == "2025-03-15"


# ------------------------------------------------------------------ contract date (ISO, own date)


def test_iso_date_on_the_line_after_the_header_number() -> None:
    got = run(
        "#ID90000020\n№333000000001/330001/00\nДоговор о государственных закупках\nОбласть\n"
        "№333000000001/330001/00\n2026-11-04\nБұдан әрі «Тапсырыс беруші» деп аталатын"
    )
    cd = got["contract_date"]
    assert cd.normalized_value == "2026-11-04"
    assert cd.rule_id == "contract_date.header_line.v1"
    assert cd.flags == ()
    assert cd.raw_value == "2026-11-04"


@pytest.mark.parametrize(
    ("date_line", "iso"),
    [
        ("«2026-11-04»", "2026-11-04"),
        ("04.11.2026 10:30", "2026-11-04"),
        ("04 ноября 2026 г.", "2026-11-04"),
    ],
)
def test_header_date_line_variants(date_line: str, iso: str) -> None:
    got = run(f"Договор\n№ 333000000001/330001/00\n{date_line}\nтекст")
    assert got["contract_date"].normalized_value == iso


def test_protocol_order_and_stamp_dates_are_not_the_contract_date() -> None:
    got = run(
        "Данный документ согласно пункту 1 статьи 7 ЗРК от 7 января 2003 года «Об электронном\n"
        "#ID90000021\n№333000000002/330002/00\nДоговор\n"
        "по итогам закупок способом Открытый конкурс от 2026-11-02 года № 17861460-ОК1, заключили\n"
        "на основании приказа Министра от 28 октября 2025 года № 629\n"
        "действует по 2026-12-31 года. Банк: БИК KKMFKZ2A от 01.02.2026"
    )
    cd = got["contract_date"]
    assert cd.status is FieldStatus.NOT_FOUND
    assert cd.reason == "no_contract_date_marker"


def test_conflicting_header_dates_are_not_guessed() -> None:
    got = run("Договор\n№ 5/1\n2026-11-04\nтекст", "Договор\n№ 5/1\n2026-11-05\nтекст")
    assert got["contract_date"].status is FieldStatus.NOT_FOUND
    assert got["contract_date"].reason == "ambiguous_contract_date"


def test_supplement_never_takes_the_base_contract_date() -> None:
    got = run(
        "#ID90000022\n№333000000003/330003/00\nЖұмыстарды мемлекеттік сатып алу туралы шартқа\n"
        "2023-03-14 № 99/7 қосымша келісім\nОбласть\n№333000000003/330003/05\nтекст"
    )
    cd = got["contract_date"]
    assert cd.status is FieldStatus.NOT_FOUND
    assert cd.reason == "supplement_own_date_absent"


def test_supplement_own_header_date_is_flagged() -> None:
    got = run(
        "#ID90000023\n№333000000004/330004/00\nДополнительное соглашение\n"
        "к договору о государственных закупках работ\n№ 99/7 от 2023-03-14\nОбласть\n"
        "№333000000004/330004/05\n2026-02-03\nтекст"
    )
    cd = got["contract_date"]
    assert cd.normalized_value == "2026-02-03"
    assert cd.flags == ("supplementary_agreement",)


def test_contract_word_with_number_and_date_in_primary_text() -> None:
    got = one("Настоящий Договор № 5 от 15.03.2025 заключен", "текст")
    assert got["contract_date"].normalized_value == "2025-03-15"


# ------------------------------------------------------------------ legal form by language

_RU_PREAMBLE = (
    'Государственное учреждение "Тест", именуемый в дальнейшем «Заказчик», с одной стороны и\n'
    'Товарищество с ограниченной ответственностью "Бета", именуемый в дальнейшем «Подрядчик»,\n'
    "с другой стороны, заключили договор о выполнении работ в соответствии с условиями\n"
    "настоящего документа и действующим законодательством Республики Казахстан.\n"
)
_KK_PREAMBLE = (
    'Бұдан әрі «Тапсырыс беруші» деп аталатын "Тест" мемлекеттік мекемесі, бір тараптан және\n'
    'бұдан әрі «Мердігер» деп аталатын "Бета" жауапкершілігі шектеулі серіктестігі, екінші\n'
    "тараптан, Қазақстан Республикасының заңнамасына сәйкес жұмыстарды орындау туралы шарт\n"
    "жасасты және төмендегі шарттарға келісті, әрі олардың орындалуына жауапты болады.\n"
)


def test_mixed_document_takes_the_first_copy_in_reading_order() -> None:
    kk_first = run(_KK_PREAMBLE, _RU_PREAMBLE)
    assert kk_first["customer"].normalized_value["legal_form"] == "ММ"  # type: ignore[index]
    assert kk_first["contractor"].normalized_value["legal_form"] == "ЖШС"  # type: ignore[index]
    ru_first = run(_RU_PREAMBLE, _KK_PREAMBLE)
    assert ru_first["customer"].normalized_value["legal_form"] == "ГУ"  # type: ignore[index]
    assert ru_first["contractor"].normalized_value["legal_form"] == "ТОО"  # type: ignore[index]


def test_document_language_decides_when_both_copies_exist() -> None:
    from qurylys.extraction.rules import contract as c

    ru_pages = pages_of(_KK_PREAMBLE, _RU_PREAMBLE)
    assert c.document_language(ru_pages) == "mixed"
    # a Russian document with a short Kazakh quotation: Kazakh letters below the 1.5% threshold
    long_ru = _RU_PREAMBLE * 6
    quote = 'Бұдан әрі «Тапсырыс беруші» деп аталатын "Тест" мемлекеттік мекемесі, «Мердігер»'
    pages = pages_of(quote + "\n" + long_ru)
    assert c.document_language(pages) == "ru"


def test_choose_party_prefers_document_language_for_equivalent_forms() -> None:
    from qurylys.extraction.rules import contract as c

    pages = pages_of(_KK_PREAMBLE, _RU_PREAMBLE)
    hits_kk, _ = c._anchored_party(pages[0], "customer")
    hits_ru, _ = c._anchored_party(pages[1], "customer")
    both = hits_kk + hits_ru
    assert c._choose_party(both, "ru").normalized["legal_form"] == "ГУ"  # type: ignore[index]
    assert c._choose_party(both, "kk").normalized["legal_form"] == "ММ"  # type: ignore[index]
    assert c._choose_party(both, "mixed").normalized["legal_form"] == "ММ"  # type: ignore[index]
    assert c._choose_party(list(reversed(both)), "unknown").normalized["legal_form"] == "ММ"  # type: ignore[index]


def test_equivalent_legal_forms() -> None:
    from qurylys.extraction.rules.normalize import equivalent_legal_form

    for ru, kk in [("ГУ", "ММ"), ("КГУ", "КММ"), ("ТОО", "ЖШС"), ("АО", "АҚ"), ("ИП", "ЖК")]:
        assert equivalent_legal_form(ru, kk) and equivalent_legal_form(kk, ru)
    assert not equivalent_legal_form("ГУ", "КММ")
    assert not equivalent_legal_form("РМК", "РМК")  # unknown forms are never merged


# ------------------------------------------------------------------ total from the purchase annex


def _annex_page(*rows: str, header: bool = True) -> str:
    head = ["Приложение 1", "Общая", "сумма,", "включая", "НДС,", "теңге", "1", "2", "3"]
    body: list[str] = []
    for tot in rows:
        body += [
            "Работа",
            "1",
            tot.split("|")[0],
            tot.split("|")[-1],
            "Область",
            "(1)",
            "30",
            *tot.split("|"),
        ]
    return "\n".join((head if header else []) + body)


def test_annex_total_single_lot_split_across_lines() -> None:
    got = run(_annex_page("78 534|220.60"), _annex_page("78 534|220.60"))
    amt = got["total_amount"]
    assert amt.normalized_value == "78534220.60"
    assert amt.rule_id == "total_amount.annex_total.v1"
    assert got["currency"].normalized_value == "KZT"


def test_prose_amount_beats_annex_total() -> None:
    got = run(
        "Общая сумма Договора составляет 1 000.00 (одна тысяча тенге).",
        _annex_page("2 000|000.00"),
    )
    assert got["total_amount"].normalized_value == "1000.00"
    assert got["total_amount"].rule_id == "total_amount.v1"


def test_annex_with_several_lots_is_not_summed_or_guessed() -> None:
    got = run(_annex_page("1 000|000.00", "2 000|000.00"))
    assert got["total_amount"].status is FieldStatus.NOT_FOUND
    assert got["total_amount"].reason == "annex_multiple_lots"


def test_annex_copies_that_disagree_are_ambiguous() -> None:
    got = run(_annex_page("1 000|000.00"), _annex_page("2 000|000.00"))
    assert got["total_amount"].reason == "annex_copies_disagree"


def test_annex_zero_lots_are_ignored() -> None:
    got = run(_annex_page("0|00", "5 000|000.00"))
    assert got["total_amount"].normalized_value == "5000000.00"
