"""Normaliser edge cases (RESEARCH_DESIGN §8.1), RU/KZ."""

import pytest

from qurylys.evaluation import normalize as nz
from qurylys.evaluation.normalize import normalization_sha256, normalize


@pytest.mark.parametrize(
    "raw",
    [
        "15.03.2025",
        "15/03/2025",
        "«15» марта 2025 г.",
        '"15" марта 2025 года',
        "15 марта 2025г.",
        "2025 жылғы 15 наурыз",
        "15 наурыз 2025 жыл",
        "2025-03-15",
        "  15.03.2025 ",
    ],
)
def test_contract_date_formats_equivalent(raw: str) -> None:
    assert normalize("contract_date", raw) == "2025-03-15"


@pytest.mark.parametrize(
    ("raw", "iso"),
    [
        ("1 января 2024", "2024-01-01"),
        ("31 желтоқсан 2024 жыл", "2024-12-31"),
        ("5 қаңтар 2025", "2025-01-05"),
        ("7 ноября 2023", "2023-11-07"),
    ],
)
def test_month_names_ru_kz(raw: str, iso: str) -> None:
    assert normalize("contract_date", raw) == iso


@pytest.mark.parametrize(
    "raw",
    [
        "15.03.25",  # two-digit year not normalised
        "03.15.2025",  # day/month swap: month 15 invalid, left raw
        "пятнадцатое марта 2025",  # date in words
        "31.02.2025",  # impossible date
    ],
)
def test_contract_date_not_normalised(raw: str) -> None:
    assert normalize("contract_date", raw) != "2025-03-15"
    assert normalize("contract_date", raw) == nz.base_clean(raw)


def test_date_day_month_swap_is_different() -> None:
    assert normalize("contract_date", "03.04.2025") == "2025-04-03"
    assert normalize("contract_date", "04.03.2025") == "2025-03-04"


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("90 (девяносто) календарных дней", "DUR:90:D:calendar"),
        ("90 күнтізбелік күн", "DUR:90:D:calendar"),
        ("45 рабочих дней", "DUR:45:D:working"),
        ("30 жұмыс күн", "DUR:30:D:working"),
        ("60 дней", "DUR:60:D:unspecified"),
        ("3 месяца", "DUR:3:M:unspecified"),
        ("до 15 мая 2026 года", "DATE:2026-05-15"),
        ("DUR:90:D:calendar", "DUR:90:D:calendar"),
        ("DATE:15.05.2026", "DATE:2026-05-15"),
    ],
)
def test_completion_deadline(raw: str, want: str) -> None:
    assert normalize("completion_deadline", raw) == want


def test_deadline_no_duration_date_conversion_and_no_words() -> None:
    assert normalize("completion_deadline", "90 дней") != normalize(
        "completion_deadline", "15.03.2025"
    )
    assert normalize("completion_deadline", "девяносто дней") == "девяносто дней"


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("1 160 000,00", "1160000"),
        ("1 160 000,50", "1160000.5"),
        ("1 160 000", "1160000"),
        ("1'160'000", "1160000"),
        ("1.160.000,00", "1160000"),
        ("1,160,000.00", "1160000"),
        ("1160000.00", "1160000"),
        ("12,5", "12.5"),
        ("0,00", "0"),
        ("1 160 000,00 тенге", "1160000"),
        ("1 160 000 ₸", "1160000"),
        ("5000 тг.", "5000"),
        ("$ 100", "100"),
        ("007", "7"),
        ("-12,50", "-12.5"),
        (1160000.0, "1160000"),
        (12, "12"),
    ],
)
def test_amounts(raw: object, want: str) -> None:
    assert normalize("total_amount", raw) == want


def test_amounts_not_normalised() -> None:
    # words / rounding / arithmetic are never applied
    assert normalize("total_amount", "один миллион") == "один миллион"
    assert normalize("total_amount", "1 160 000,00 (один миллион) тенге") != "1160000"
    assert normalize("total_amount", "1160000") != normalize("total_amount", "1160000.01")
    assert normalize("total_amount", "1 299 200") != normalize("total_amount", "1 160 000")  # VAT


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("тенге", "KZT"),
        ("теңге", "KZT"),
        ("тг", "KZT"),
        ("₸", "KZT"),
        ("KZT", "KZT"),
        ("руб.", "RUB"),
        ("USD", "USD"),
        ("$", "USD"),
        ("доллар", "USD"),
        ("Тенге", "KZT"),
    ],
)
def test_currency(raw: str, want: str) -> None:
    assert normalize("currency", raw) == want


@pytest.mark.parametrize(
    "raw",
    [
        "ТОО «Құрылыс»",
        "«Құрылыс» ЖШС",
        'ЖШС "Құрылыс"',
        "LLP Құрылыс",
        "ТОО Құрылыс",
        "Товарищество с ограниченной ответственностью «Құрылыс»",
        "  тоо  «ҚҰРЫЛЫС»  ",
    ],
)
def test_party_llp_equivalence(raw: str) -> None:
    assert normalize("customer", raw) == "LLP|құрылыс"


def test_party_other_legal_forms() -> None:
    assert normalize("contractor", "АО «Бетон»") == normalize("contractor", "«Бетон» АҚ")
    assert normalize("contractor", "АО «Бетон»") == "JSC|бетон"
    assert normalize("contractor", "ИП Иванов") == normalize("contractor", "ЖК Иванов")
    assert normalize("contractor", "РГП «Қазсу»") == normalize("contractor", "РМК «Қазсу»")
    assert normalize("contractor", "ГКП «Су»") == normalize("contractor", "МКК «Су»")
    assert normalize("contractor", "ГККП «Су»") == normalize("contractor", "МКҚК «Су»")
    assert normalize("contractor", "ГУ «Су»") == normalize("contractor", "ММ «Су»")
    assert normalize("contractor", "ГКП «Су»") != normalize("contractor", "ГККП «Су»")
    assert normalize("customer", "ТОО «Бетон»") != normalize("customer", "АО «Бетон»")


def test_party_yo_and_quotes_but_no_kazakh_folding() -> None:
    assert normalize("customer", "ТОО «Берёза»") == normalize("customer", "ТОО Береза")
    assert normalize("customer", "ТОО «Құрылыс»") != normalize("customer", "ТОО «Курылыс»")
    for k, r in zip("әғқңөұүһі", "агкнyyуhи", strict=True):
        assert normalize("customer", f"ТОО {k}") != normalize("customer", f"ТОО {r}")


def test_party_legal_form_not_inside_word() -> None:
    # 'Аонис' starts with 'ао' but is not a legal form
    assert normalize("customer", "Аонис") == "|аонис"


@pytest.mark.parametrize(
    "raw",
    ["№ 12/3-А", "No. 12/3-A", "N12/3-А", "#12/3-A", "12 / 3 - A", "12/3–A", "12/3—А"],
)
def test_contract_number_equivalents(raw: str) -> None:
    assert normalize("contract_number", raw) == "12/3-A"


def test_contract_number_not_normalised() -> None:
    assert normalize("contract_number", "12/3") != normalize("contract_number", "12")
    assert normalize("contract_number", "12-A") != normalize("contract_number", "12-B")
    assert normalize("contract_number", "NA-12") == "NA-12"  # N not a prefix before a letter


def test_homoglyphs_cyrillic_to_latin() -> None:
    cyr = "АВЕКМНОРСТУХ"
    lat = "ABEKMHOPCTYX"
    assert normalize("contract_number", cyr + "-1") == lat + "-1"
    assert normalize("item_code", "ВК-1") == normalize("item_code", "BK-1")


def test_item_code_trailing_dot_only_for_item_code() -> None:
    assert normalize("item_code", "1.2.3.") == "1.2.3"
    assert normalize("contract_number", "12.") == "12."


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("м3", "m3"),
        ("м³", "m3"),
        ("куб. м", "m3"),
        ("куб.м", "m3"),
        ("м.куб", "m3"),
        ("текше метр", "m3"),
        ("М3", "m3"),
        ("м2", "m2"),
        ("м²", "m2"),
        ("кв. м", "m2"),
        ("шаршы метр", "m2"),
        ("м", "m"),
        ("п.м.", "m"),
        ("пог. м", "m"),
        ("метр", "m"),
        ("қума метр", "m"),
        ("т", "t"),
        ("тн", "t"),
        ("тонна", "t"),
        ("кг", "kg"),
        ("шт", "pcs"),
        ("дана", "pcs"),
        ("компл", "set"),
        ("жиынтық", "set"),
        ("чел.-ч", "man_h"),
        ("адам-сағ", "man_h"),
    ],
)
def test_units(raw: str, want: str) -> None:
    assert normalize("unit", raw) == want


def test_units_not_converted_or_merged() -> None:
    assert normalize("unit", "100 кг") != normalize("unit", "т")
    assert normalize("unit", "m") != normalize("unit", "m2")
    assert normalize("unit", "ящик") == "ящик"  # unknown kept as normalised raw text


def test_description_rules() -> None:
    assert normalize("description", "  Бетон   М300 Ёлка. ") == "бетон м300 елка"
    assert normalize("description", "Бетон М300;") == normalize("description", "бетон м300")
    # nothing else: internal punctuation is kept
    assert normalize("description", "бетон, м300") != normalize("description", "бетон м300")


def test_null_and_empty() -> None:
    assert normalize("customer", None) is None
    assert normalize("unit", "   ") is None
    assert normalize("item_code", "") is None
    assert normalize("contract_number", " ") is None


def test_global_steps() -> None:
    assert nz.base_clean("a   b\t\n c") == "a b c"
    assert nz.base_clean("а‐б‑в–г—д") == "а-б-в-г-д"
    # NFC: decomposed й -> composed
    assert nz.base_clean("й") == "й"


def test_hash_stable_and_sensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    h = normalization_sha256()
    assert h == normalization_sha256()
    assert len(h) == 64
    monkeypatch.setitem(nz.UNIT_LEXICON, "ящик", "box")
    assert normalization_sha256() != h


def test_not_normalized_list_covers_every_field() -> None:
    assert set(nz.NOT_NORMALIZED) == set(nz.FIELD_KINDS)
    assert nz.NORMALIZATION_VERSION
