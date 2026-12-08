"""Normaliser 1.4.0: exact fractional durations, KZ inflected dates, month-precision dates,
invalid dates reported (never coerced), and RU<->KZ canonical parity. Synthetic strings only."""

import pytest

from qurylys.evaluation import normalize as nz
from qurylys.evaluation.normalize import normalize, parse_status, scan_dates, scan_durations

DL = "completion_deadline"
CD = "contract_date"


# --- 1. durations ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("4,5 месяцев", "DUR:4.5:M:unspecified"),
        ("8,5 месяца", "DUR:8.5:M:unspecified"),
        ("8,5 ай", "DUR:8.5:M:unspecified"),
        ("4.5 months", "DUR:4.5:M:unspecified"),
        ("0,5 дня", "DUR:0.5:D:unspecified"),
        ("4,50 месяцев", "DUR:4.5:M:unspecified"),  # trailing zero is not a different value
        ("в течение 2,5 месяцев с даты подписания", "DUR:2.5:M:unspecified"),
        ("бастап 3,5 ай ішінде", "DUR:3.5:M:unspecified"),
    ],
)
def test_fractional_durations_are_exact(raw: str, want: str) -> None:
    assert normalize(DL, raw) == want
    assert parse_status(DL, raw) == "parsed"


@pytest.mark.parametrize("raw", ["4,5 месяцев", "8,5 ай"])
def test_fraction_is_never_rounded_or_truncated(raw: str) -> None:
    out = normalize(DL, raw)
    assert out not in ("DUR:5:M:unspecified", "DUR:4:M:unspecified", "DUR:8:M:unspecified")
    assert out not in ("DUR:9:M:unspecified",)
    # the lenient grounding scanner must not invent an integer reading either
    assert all(":5:" not in s and ":8:" not in s for s in scan_durations(raw))


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        # RU days, every inflection, calendar / working / unspecified
        ("1 день", "DUR:1:D:unspecified"),
        ("2 дня", "DUR:2:D:unspecified"),
        ("10 дней", "DUR:10:D:unspecified"),
        ("90 календарных дней", "DUR:90:D:calendar"),
        ("21 календарный день", "DUR:21:D:calendar"),
        ("45 рабочих дней", "DUR:45:D:working"),
        ("90 (девяносто) календарных дней", "DUR:90:D:calendar"),
        ("60 (шестьдесят) рабочих дней", "DUR:60:D:working"),
        # RU months / years / weeks
        ("1 месяц", "DUR:1:M:unspecified"),
        ("3 месяца", "DUR:3:M:unspecified"),
        ("7 месяцев", "DUR:7:M:unspecified"),
        ("3 мес.", "DUR:3:M:unspecified"),
        ("12 календарных месяцев", "DUR:12:M:calendar"),
        ("1 год", "DUR:1:Y:unspecified"),
        ("2 года", "DUR:2:Y:unspecified"),
        ("5 лет", "DUR:5:Y:unspecified"),
        ("1 неделя", "DUR:1:W:unspecified"),
        ("2 недели", "DUR:2:W:unspecified"),
        ("6 недель", "DUR:6:W:unspecified"),
        # KZ
        ("10 күн", "DUR:10:D:unspecified"),
        ("90 күнтізбелік күн", "DUR:90:D:calendar"),
        ("90 (тоқсан) күнтізбелік күн", "DUR:90:D:calendar"),
        ("60 жұмыс күні", "DUR:60:D:working"),
        ("30 жұмыс күн", "DUR:30:D:working"),
        ("7 ай", "DUR:7:M:unspecified"),
        ("8 ай ішінде", "DUR:8:M:unspecified"),
        ("1 жыл", "DUR:1:Y:unspecified"),
        ("2 апта", "DUR:2:W:unspecified"),
        # canonical input is idempotent (and re-canonicalised)
        ("DUR:4.5:M:unspecified", "DUR:4.5:M:unspecified"),
        ("DUR:4.50:M:unspecified", "DUR:4.5:M:unspecified"),
        ("DUR:2:Y:unspecified", "DUR:2:Y:unspecified"),
        ("DUR:90:D:calendar", "DUR:90:D:calendar"),
    ],
)
def test_duration_forms(raw: str, want: str) -> None:
    assert normalize(DL, raw) == want
    assert normalize(DL, want) == want  # idempotent


def test_duration_units_are_not_converted() -> None:
    assert normalize(DL, "1 год") != normalize(DL, "12 месяцев")
    assert normalize(DL, "2 недели") != normalize(DL, "14 дней")


@pytest.mark.parametrize("raw", ["1,500 дней", "2.250 дней"])
def test_ambiguous_decimal_or_thousands_is_reported_not_guessed(raw: str) -> None:
    assert normalize(DL, raw) == nz.base_clean(raw)
    assert parse_status(DL, raw) == "ambiguous"
    assert len(scan_durations(raw)) == 2  # lenient scanner admits both readings


@pytest.mark.parametrize(
    "raw",
    ["до конца 2026 года", "2026 жылдың соңына дейін", "4,5-5 месяцев", "девяносто дней"],
)
def test_calendar_year_ranges_and_words_are_not_durations(raw: str) -> None:
    assert normalize(DL, raw) == nz.base_clean(raw)
    assert parse_status(DL, raw) == "unparsed"
    assert not any(s.startswith("DUR:2026:") for s in scan_durations(raw))


# --- 2. dates -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("2025 жылғы 4 қыркүйек", "2025-09-04"),
        ("2026 жылғы 04 қыркүйектегі", "2026-09-04"),
        ("2025 жылғы «4» қыркүйек", "2025-09-04"),
        ("2025 ж. 4 қыркүйек", "2025-09-04"),
        ("2025 жылдың 4 қыркүйегі", "2025-09-04"),
        ("«04» қыркүйек 2025 ж.", "2025-09-04"),
        ("4 қыркүйектегі 2025 жылғы", "2025-09-04"),
        ("2025 жылғы 1 наурыздағы", "2025-03-01"),
        ("2025 жылғы 15 мамырда", "2025-05-15"),
        ("2025 жылғы 10 қаңтардан бастап", "2025-01-10"),
        ("2025 жылғы 30 маусымның", "2025-06-30"),
        ("4 сентября 2025 г.", "2025-09-04"),
        ("«04» сентября 2025 года", "2025-09-04"),
        ("до 31 декабря 2025 года", "2025-12-31"),
    ],
)
def test_contract_date_forms(raw: str, want: str) -> None:
    assert normalize(CD, raw) == want
    assert normalize(CD, want) == want
    assert parse_status(CD, raw) == "parsed"


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("2025 жылғы 4 қыркүйекке дейін", "DATE:2025-09-04"),
        ("2025 жылғы 20 қарашаға дейін", "DATE:2025-11-20"),
        ("2025 жылғы 31 желтоқсанға дейін", "DATE:2025-12-31"),
        ("2025 жылдың 31 желтоқсан айы", "DATE:2025-12-31"),
        ("2025 жылғы 1 қазанға дейін", "DATE:2025-10-01"),
        ("15.12.2025 жылға дейін", "DATE:2025-12-15"),
        ("до 31 декабря 2025 года", "DATE:2025-12-31"),
        ("до 20 ноября 2025 г.", "DATE:2025-11-20"),
    ],
)
def test_deadline_date_forms(raw: str, want: str) -> None:
    assert normalize(DL, raw) == want
    assert normalize(DL, want) == want


@pytest.mark.parametrize(
    "raw", ["4 қыркүйекке дейін", "20 қарашаға дейін", "04 қыркүйектегі", "до 4 сентября"]
)
def test_day_month_without_year_never_invents_a_year(raw: str) -> None:
    assert normalize(DL, raw) == nz.base_clean(raw)
    assert normalize(CD, raw) == nz.base_clean(raw)
    assert parse_status(DL, raw) == "unparsed"
    assert scan_dates(raw) == []


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("февраль 2026 г.", "2026-02"),
        ("в феврале 2026 года", "2026-02"),
        ("2026 жылғы ақпан", "2026-02"),
        ("2026 жылдың ақпанында", "2026-02"),
        ("2026-02", "2026-02"),
    ],
)
def test_month_year_is_month_precision(raw: str, want: str) -> None:
    assert normalize(CD, raw) == want
    assert normalize(DL, raw) == f"DATE:{want}"
    assert normalize(DL, f"DATE:{want}") == f"DATE:{want}"
    assert parse_status(CD, raw) == "parsed_month"
    # a month value is never equal to any day of that month
    assert normalize(CD, raw) != normalize(CD, "1 февраля 2026 г.")


@pytest.mark.parametrize(
    "raw",
    [
        "пятнадцатое марта 2025",  # genitive month: a day is present (in words)
        "до марта 2026 года",  # genitive month without a day: not read as month precision
        "2026 жылғы ақпанның он бесі",  # KZ genitive month: a day follows (in words)
        "он бес ақпан 2026 ж.",  # KZ month-first: a word day may precede
        "2026 жылғы ақпан айының 15-і",  # day digits outside the match
    ],
)
def test_month_year_never_drops_a_day(raw: str) -> None:
    for field in (CD, DL):
        out = normalize(field, raw)
        assert out == nz.base_clean(raw)
        assert parse_status(field, raw) == "unparsed"


def test_day_date_is_not_split_into_a_month_reading() -> None:
    # "сентября 2025" inside a day date must not compete with the day date
    assert normalize(CD, "4 сентября 2025 г.") == "2025-09-04"
    assert scan_dates("4 сентября 2025 г.") == ["2025-09-04"]


@pytest.mark.parametrize(
    "raw",
    ["31 сентября 2025", "до 31 сентября 2025 года", "2025 жылғы 31 қыркүйек", "30.02.2025"],
)
def test_invalid_dates_reported_never_coerced(raw: str) -> None:
    for field in (CD, DL):
        out = normalize(field, raw)
        assert out == nz.base_clean(raw)
        assert out not in ("2025-09-30", "2025-10-01", "2025-09", "DATE:2025-09-30")
        assert parse_status(field, raw) == "invalid_date"
    assert scan_dates(raw) == []


def test_parse_status_rejects_other_fields_and_empty() -> None:
    with pytest.raises(ValueError):
        parse_status("total_amount", "1")
    assert parse_status(CD, "  ") == "empty"
    assert set(nz.PARSE_STATUSES) >= {"parsed", "parsed_month", "invalid_date", "ambiguous"}


# --- 3. RU <-> KZ parity ----------------------------------------------------------------------

PARITY = [
    (DL, "4,5 месяцев", "4,5 ай"),
    (DL, "8,5 месяца", "8,5 ай"),
    (DL, "90 (девяносто) календарных дней", "90 (тоқсан) күнтізбелік күн"),
    (DL, "60 рабочих дней", "60 жұмыс күні"),
    (DL, "10 дней", "10 күн"),
    (DL, "7 месяцев", "7 ай"),
    (DL, "1 год", "1 жыл"),
    (DL, "2 недели", "2 апта"),
    (DL, "до 31 декабря 2025 года", "2025 жылғы 31 желтоқсанға дейін"),
    (DL, "до 20 ноября 2025 г.", "2025 жылғы 20 қарашаға дейін"),
    (DL, "февраль 2026 г.", "2026 жылғы ақпан"),
    (CD, "4 сентября 2025 г.", "2025 жылғы 4 қыркүйек"),
    (CD, "4 сентября 2025 г.", "2025 жылғы 04 қыркүйектегі"),
    (CD, "февраль 2026 г.", "2026 жылғы ақпан"),
]


@pytest.mark.parametrize(("field", "ru", "kz"), PARITY)
def test_ru_kz_parity(field: str, ru: str, kz: str) -> None:
    a, b = normalize(field, ru), normalize(field, kz)
    assert a == b
    assert a is not None and (a.startswith(("DUR:", "DATE:")) or a[:4].isdigit())


# --- regressions: already-supported inputs keep their canonical -----------------------------


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("15.03.2025", "2025-03-15"),
        ("2025-03-15", "2025-03-15"),
        ("«15» марта 2025 г.", "2025-03-15"),
        ("2025 жылғы 15 наурыз", "2025-03-15"),
    ],
)
def test_existing_date_forms_unchanged(raw: str, want: str) -> None:
    assert normalize(CD, raw) == want


@pytest.mark.parametrize(
    "raw",
    ["30-90 календарных дней", "90 дней после 15.03.2025", "до 15.03.2025, но не более 90 дней"],
)
def test_ranges_and_mixes_still_raw(raw: str) -> None:
    assert normalize(DL, raw) == nz.base_clean(raw)
