# ruff: noqa: RUF001, RUF003
"""Frozen per-field normaliser ``norm_f`` (RESEARCH_DESIGN §8, §8.1, §8.2).

The same normaliser is applied to gold and to predictions. Everything the spec says is
*not* normalised is listed in ``NOT_NORMALIZED`` and is deliberately left untouched (values
that fail to parse fall back to their cleaned text, so they simply compare as different).

The rule tables below are hashed by ``normalization_sha256()`` for the freeze manifest
(RESEARCH_DESIGN §8.2, §15.2). Any change to a table or to the logic must bump
``NORMALIZATION_VERSION``.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal, InvalidOperation

from qurylys.evaluation import codehash

NORMALIZATION_VERSION = "1.5.0"
# 1.1.0: idempotent party canonical form, structured party input.
# 1.2.0: dates/deadlines must be one complete value (every digit inside the matched date or
#        duration; ranges and date+duration mixes stay raw); English duration words;
#        party accepted-core comparison (8.3); hash covers this file's source (15.2).
# 1.3.0: decimal canonicalization preserves every digit independent of Decimal context;
#        reject malformed thousands grouping instead of merging it into another value.
# 1.4.0: fractional durations are exact ("4,5 месяцев" -> DUR:4.5:M, never 5); week/year
#        units (W/Y, no conversion); KZ inflected month names (қыркүйектегі, қарашаға) and
#        "ж." year word; month-precision dates (YYYY-MM, "февраль 2026 г.", "2026 жылғы
#        ақпан"); impossible dates are reported (parse_status) and never coerced; a duration
#        inside a date ("2026 года") is not a duration; ``parse_status`` reporting helper.

# --- rule tables (hashed) -----------------------------------------------------------------

# §8 global steps: NBSP / narrow NBSP -> space, dash variants -> '-'.
_SPACE_LIKE = {" ": " ", " ": " "}
_DASHES = {"‐": "-", "‑": "-", "–": "-", "—": "-"}

# §8.1 contract_number / item_code: Cyrillic homoglyphs -> Latin (А В Е К М Н О Р С Т У Х).
HOMOGLYPHS: dict[str, str] = {
    "А": "A",
    "В": "B",
    "Е": "E",
    "К": "K",
    "М": "M",
    "Н": "H",
    "О": "O",
    "Р": "P",
    "С": "C",
    "Т": "T",
    "У": "Y",
    "Х": "X",
}
NUMBER_PREFIXES: tuple[str, ...] = ("№", "NO.", "NO", "N", "#")

# §8.1 contract_date: RU (nominative + genitive) and KZ month names.
MONTHS: dict[str, int] = {
    "январь": 1, "января": 1, "февраль": 2, "февраля": 2, "март": 3, "марта": 3,
    "апрель": 4, "апреля": 4, "май": 5, "мая": 5, "июнь": 6, "июня": 6,
    "июль": 7, "июля": 7, "август": 8, "августа": 8, "сентябрь": 9, "сентября": 9,
    "октябрь": 10, "октября": 10, "ноябрь": 11, "ноября": 11, "декабрь": 12, "декабря": 12,
    "қаңтар": 1, "ақпан": 2, "наурыз": 3, "сәуір": 4, "мамыр": 5, "маусым": 6,
    "шілде": 7, "тамыз": 8, "қыркүйек": 9, "қазан": 10, "қараша": 11, "желтоқсан": 12,
}  # fmt: skip
# Month-year values (month precision, the day is never invented) are read ONLY from forms that
# cannot hide a day written in words: a RU nominative / prepositional month before the year
# ("февраль 2026 г.", "в феврале 2026 года") - never the genitive ("пятнадцатое марта 2025"
# has a day) - and the KZ year-first form "2026 жылғы ақпан" with a non-genitive month (never
# "ақпанның он бесі", never month-first "ақпан 2026", where a word day may precede).
MONTH_YEAR_RU: dict[str, int] = {
    "январь": 1, "февраль": 2, "март": 3, "апрель": 4, "май": 5, "июнь": 6, "июль": 7,
    "август": 8, "сентябрь": 9, "октябрь": 10, "ноябрь": 11, "декабрь": 12,
    "январе": 1, "феврале": 2, "марте": 3, "апреле": 4, "мае": 5, "июне": 6, "июле": 7,
    "августе": 8, "сентябре": 9, "октябре": 10, "ноябре": 11, "декабре": 12,
}  # fmt: skip
# KZ month stems (the month names above, with the k->g alternation of қыркүйек before a vowel:
# қыркүйек-ке, қыркүйек-тегі, қыркүйег-і). A KZ month may carry ONE possessive and ONE case
# suffix from the closed lists below; anything else is not a month token.
KZ_MONTH_STEMS: dict[str, int] = {
    "қаңтар": 1, "ақпан": 2, "наурыз": 3, "сәуір": 4, "мамыр": 5, "маусым": 6,
    "шілде": 7, "тамыз": 8, "қыркүйек": 9, "қыркүйег": 9, "қазан": 10, "қараша": 11,
    "желтоқсан": 12,
}  # fmt: skip
KZ_POSSESSIVE_SUFFIXES: tuple[str, ...] = ("ы", "і", "сы", "сі")
KZ_CASE_SUFFIXES: tuple[str, ...] = (
    "ндағы", "ндегі", "дағы", "дегі", "тағы", "тегі", "ғы", "гі", "қы", "кі",  # attributive
    "нда", "нде", "да", "де", "та", "те",  # locative
    "на", "не", "ға", "ге", "қа", "ке", "а", "е",  # dative
    "ның", "нің", "дың", "дің", "тың", "тің",  # genitive
    "нан", "нен", "дан", "ден", "тан", "тен",  # ablative
)  # fmt: skip
KZ_GENITIVE_SUFFIXES: tuple[str, ...] = ("ның", "нің", "дың", "дің", "тың", "тің")
# KZ year word after the 4-digit year: жыл, жылғы, жылдың, жылы, ж., ж
KZ_YEAR_WORD = r"(?:жыл\w*|ж(?!\w)\.?)"

# §8.1 completion_deadline duration units -> canonical unit letter (no unit conversion:
# 1 год != 12 месяцев, 2 недели != 14 дней). Patterns are matched on folded text.
DURATION_UNITS: dict[str, str] = {
    "D": r"дн\w*|день|дня|күн\w*|days?",
    "W": r"недел\w*|апта\w*|weeks?",
    "M": r"мес\w*|ай\w*|months?",
    "Y": r"год|года|лет|жыл\w*|years?",
}
DURATION_KINDS: dict[str, tuple[str, ...]] = {
    "calendar": ("календарн", "күнтізбелік", "calendar"),
    "working": ("рабоч", "жұмыс", "working", "business"),
}
# Parse statuses reported by ``parse_status`` (date / deadline fields only).
PARSE_STATUSES: tuple[str, ...] = (
    "parsed",  # one complete day date or duration
    "parsed_month",  # month-precision date (YYYY-MM): no day is invented
    "invalid_date",  # a date-shaped value that is not a calendar date ("31 сентября 2025")
    "ambiguous",  # e.g. "1,500 дней": decimal comma or thousands separator; no value chosen
    "unparsed",  # anything else (ranges, words, mixes, missing year) - kept as raw text
    "empty",
)

# §8.1 currency -> ISO 4217. Keys are casefolded, without dots.
CURRENCY_ALIASES: dict[str, str] = {
    "тенге": "KZT", "теңге": "KZT", "тг": "KZT", "тнг": "KZT", "₸": "KZT", "kzt": "KZT",
    "руб": "RUB", "рубль": "RUB", "рубля": "RUB", "рублей": "RUB", "rub": "RUB", "₽": "RUB",
    "usd": "USD", "$": "USD", "доллар": "USD", "доллара": "USD", "долларов": "USD",
    "доллары": "USD", "долл": "USD", "долларсша": "USD", "долларовсша": "USD",
    "eur": "EUR", "€": "EUR", "евро": "EUR",
}  # fmt: skip

# §8.1 unit lexicon. Keys are ``_unit_key`` forms (casefold; '.', space, '-' removed).
UNIT_LEXICON: dict[str, str] = {
    "м3": "m3", "м³": "m3", "кубм": "m3", "мкуб": "m3", "кубметр": "m3", "текшеметр": "m3",
    "m3": "m3", "m³": "m3",
    "м2": "m2", "м²": "m2", "квм": "m2", "мкв": "m2", "шаршыметр": "m2", "m2": "m2", "m²": "m2",
    "м": "m", "пм": "m", "погм": "m", "метр": "m", "қумаметр": "m", "m": "m",
    "т": "t", "тн": "t", "тонна": "t", "t": "t",
    "кг": "kg", "kg": "kg",
    "шт": "pcs", "дана": "pcs", "pcs": "pcs",
    "компл": "set", "жиынтық": "set", "set": "set",
    "челч": "man_h", "адамсағ": "man_h",
    # 1.5.0: spelled-out and inflected forms of the same units (glossary <-> normaliser check)
    "кубическийметр": "m3", "кубическихметра": "m3", "кубическихметров": "m3",
    "кубометр": "m3", "кубометров": "m3", "м/куб": "m3", "текшем": "m3", "текшеметрі": "m3",
    "квадратныйметр": "m2", "квадратныхметра": "m2", "квадратныхметров": "m2",
    "шаршым": "m2", "шаршыметрі": "m2",
    "мп": "m", "погонныйметр": "m", "погонныхметра": "m", "погонныхметров": "m",
    "қумам": "m", "қумаметрі": "m",
    "тонн": "t", "тонны": "t",
    "штука": "pcs", "штуки": "pcs", "штук": "pcs",
    "комплект": "set", "комплекта": "set", "комплектов": "set", "кпл": "set",
}  # fmt: skip

# §8.1 customer / contractor legal forms (casefolded surface forms) -> code.
LEGAL_FORMS: dict[str, tuple[str, ...]] = {
    "LLP": ("тоо", "жшс", "llp", "товарищество с ограниченной ответственностью",
            "жауапкершілігі шектеулі серіктестік", "жауапкершілігі шектеулі серіктестігі"),
    "JSC": ("ао", "ақ", "jsc", "акционерное общество", "акционерлік қоғам"),
    "IE": ("ип", "жк", "ie", "индивидуальный предприниматель", "жеке кәсіпкер"),
    "GU": ("гу", "мм", "государственное учреждение", "мемлекеттік мекеме"),
    "RGP": ("ргп", "рмк", "республиканское государственное предприятие",
            "республикалық мемлекеттік кәсіпорын"),
    "GKP": ("гкп", "мкк", "государственное коммунальное предприятие",
            "мемлекеттік коммуналдық кәсіпорын"),
    "GKKP": ("гккп", "мкқк", "государственное коммунальное казенное предприятие",
             "мемлекеттік коммуналдық қазыналық кәсіпорын"),
    # 1.5.0: communal / republican forms in their own word order are kept as their own codes
    # (never merged with GU / GKP / GKKP: they are written differently in the registry).
    "KGU": ("кгу", "кмм", "коммунальное государственное учреждение",
            "коммуналдық мемлекеттік мекеме"),
    "KGP": ("кгп", "кмк", "коммунальное государственное предприятие",
            "коммуналдық мемлекеттік кәсіпорын"),
    "KGKP": ("кгкп", "кмқк", "коммунальное государственное казенное предприятие",
             "коммуналдық мемлекеттік қазыналық кәсіпорын"),
    "RGKP": ("ргкп", "рмқк", "республиканское государственное казенное предприятие",
             "республикалық мемлекеттік қазыналық кәсіпорын"),
    "NJSC": ("нао", "кеақ", "некоммерческое акционерное общество",
             "коммерциялық емес акционерлік қоғам"),
}  # fmt: skip
QUOTE_CHARS = "«»“”„\"'`‘’"

FIELD_KINDS: dict[str, str] = {
    "contract_number": "number_code",
    "item_code": "number_code_dot",
    "contract_date": "date",
    "completion_deadline": "deadline",
    "total_amount": "decimal",
    "quantity": "decimal",
    "unit_price": "decimal",
    "line_total": "decimal",
    "currency": "currency",
    "customer": "party",
    "contractor": "party",
    "unit": "unit",
    "description": "description",
}

# §8.1 "NOT normalised (counts as different)" column, kept explicit and hashed.
NOT_NORMALIZED: dict[str, tuple[str, ...]] = {
    "contract_number": ("different digits/letters", "missing segments (12/3 != 12)"),
    "item_code": ("different digits/letters", "missing segments (12/3 != 12)"),
    "contract_date": (
        "two-digit years",
        "dates in words",
        "day/month swaps",
        "a missing year is never invented",
        "a month-year value never gets a day (YYYY-MM != YYYY-MM-DD)",
        "impossible dates (31 сентября) are never coerced",
    ),
    "completion_deadline": (
        "duration <-> date conversion",
        "numbers in words only",
        "duration unit conversion (1 год != 12 месяцев, 2 недели != 14 дней)",
        "rounding of fractional durations (4,5 месяцев != 5 месяцев)",
    ),
    "total_amount": (
        "arithmetic of any kind (no VAT add/remove, no qty x price)",
        "amounts in words (incl. parenthesised words)",
        "rounding",
        "amounts with unit suffixes",
    ),
    "quantity": ("arithmetic", "amounts in words", "rounding"),
    "unit_price": ("arithmetic", "amounts in words", "rounding"),
    "line_total": ("arithmetic", "amounts in words", "rounding"),
    "currency": (),
    "customer": (
        "Kazakh letters (ә ғ қ ң ө ұ ү һ і) are not folded to Russian lookalikes",
        "no abbreviation expansion of the name core",
        "name core must equal an accepted form (8.3)",
    ),
    "contractor": (
        "Kazakh letters (ә ғ қ ң ө ұ ү һ і) are not folded to Russian lookalikes",
        "no abbreviation expansion of the name core",
        "name core must equal an accepted form (8.3)",
    ),
    "unit": ("unit conversion (100 кг != 0.1 т)", "m != m2", "unknown units kept as raw text"),
    "description": ("anything beyond NFC, yo->e, whitespace, trailing punctuation",),
}

_DESCRIPTION_TRAILING = " .,;:!?"


def _rule_tables() -> dict[str, object]:
    return {
        "version": NORMALIZATION_VERSION,
        "global_steps": [
            "NFC",
            "nbsp/narrow nbsp -> space",
            "collapse whitespace",
            "dash variants -> '-'",
            "trim",
        ],
        "space_like": _SPACE_LIKE,
        "dashes": _DASHES,
        "homoglyphs": HOMOGLYPHS,
        "number_prefixes": list(NUMBER_PREFIXES),
        "months": MONTHS,
        "month_year_ru": MONTH_YEAR_RU,
        "kz_genitive_suffixes_not_month_year": list(KZ_GENITIVE_SUFFIXES),
        "kz_month_stems": KZ_MONTH_STEMS,
        "kz_possessive_suffixes": list(KZ_POSSESSIVE_SUFFIXES),
        "kz_case_suffixes": list(KZ_CASE_SUFFIXES),
        "kz_year_word": KZ_YEAR_WORD,
        "duration_units": DURATION_UNITS,
        "duration_kinds": {k: list(v) for k, v in DURATION_KINDS.items()},
        "duration_year_max_integer_digits": 3,
        "parse_statuses": list(PARSE_STATUSES),
        "currency_aliases": CURRENCY_ALIASES,
        "unit_lexicon": UNIT_LEXICON,
        "legal_forms": {k: list(v) for k, v in LEGAL_FORMS.items()},
        "quote_chars": QUOTE_CHARS,
        "field_kinds": FIELD_KINDS,
        "not_normalized": {k: list(v) for k, v in NOT_NORMALIZED.items()},
        "description_trailing": _DESCRIPTION_TRAILING,
    }


def rules_sha256() -> str:
    """SHA-256 over the canonical JSON of the rule tables only."""
    blob = json.dumps(_rule_tables(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def normalization_sha256() -> str:
    """SHA-256 over the rule tables AND the normaliser source (RESEARCH_DESIGN §8.2, §15.2).

    Hashing the tables alone would let a logic change pass verification unnoticed.
    """
    return codehash.combined_sha256(
        {"rules": rules_sha256(), **codehash.files_sha256(codehash.NORMALIZATION_FILES)}
    )


# --- global cleaning (§8) -----------------------------------------------------------------


def base_clean(s: str) -> str:
    """NFC; NBSP/narrow NBSP -> space; dash variants -> '-'; collapse whitespace; trim."""
    s = unicodedata.normalize("NFC", s)
    for k, v in _SPACE_LIKE.items():
        s = s.replace(k, v)
    for k, v in _DASHES.items():
        s = s.replace(k, v)
    return re.sub(r"\s+", " ", s).strip()


def fold_text(s: str) -> str:
    """base_clean + casefold + yo->e + quotes -> space; used for names, dates and scanning."""
    s = base_clean(s).casefold().replace("ё", "е")
    s = s.translate({ord(c): " " for c in QUOTE_CHARS})
    return re.sub(r"\s+", " ", s).strip()


# --- contract_number / item_code ---------------------------------------------------------

_HOMOGLYPH_TABLE = {ord(k): v for k, v in HOMOGLYPHS.items()}
_PREFIX_RE = re.compile(r"^(?:№|#|NO\.?(?=\s*\d)|N(?=\s*\d))\s*")


def norm_code(raw: str, *, strip_trailing_dot: bool) -> str:
    s = base_clean(raw).upper().translate(_HOMOGLYPH_TABLE)
    s = _PREFIX_RE.sub("", s)
    s = s.replace(" ", "")
    if strip_trailing_dot:
        s = s.rstrip(".")
    return s


# --- dates and deadlines -----------------------------------------------------------------


def _alt(words: Iterable[str]) -> str:
    """Regex alternation of literal words, longest first (so no prefix shadows a longer one)."""
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


_RU_MONTH_ALT = _alt(k for k in MONTHS if k not in KZ_MONTH_STEMS)
_KZ_MONTH_ALT = _alt(KZ_MONTH_STEMS)
_KZ_POSS = rf"(?:{_alt(KZ_POSSESSIVE_SUFFIXES)})?"
_KZ_SUFFIX = rf"{_KZ_POSS}(?:{_alt(KZ_CASE_SUFFIXES)})?"
_KZ_SUFFIX_NO_GENITIVE = (
    rf"{_KZ_POSS}(?:{_alt(c for c in KZ_CASE_SUFFIXES if c not in KZ_GENITIVE_SUFFIXES)})?"
)


def _month_re(tag: str, mode: str = "day") -> str:
    """One month token. ``mode``: "day" = any RU form or a KZ stem with one possessive + one
    case suffix (a day number is part of the match); "ru_month_year" = RU nominative /
    prepositional only; "kz_month_year" = KZ stem without a genitive suffix. Group names carry
    ``tag`` so the pattern can be embedded in several compiled regexes."""
    if mode == "ru_month_year":
        return rf"(?P<{tag}my>{_alt(MONTH_YEAR_RU)})(?!\w)"
    suffix = _KZ_SUFFIX_NO_GENITIVE if mode == "kz_month_year" else _KZ_SUFFIX
    alts = [rf"(?P<{tag}kz>{_KZ_MONTH_ALT}){suffix}"]
    if mode == "day":
        alts.insert(0, rf"(?P<{tag}ru>{_RU_MONTH_ALT})")
    return rf"(?:{'|'.join(alts)})(?!\w)"


def _month_no(m: re.Match[str], tag: str) -> int:
    groups = m.groupdict()
    if groups.get(f"{tag}ru"):
        return MONTHS[groups[f"{tag}ru"]]
    if groups.get(f"{tag}kz"):
        return KZ_MONTH_STEMS[groups[f"{tag}kz"]]
    return MONTH_YEAR_RU[groups[f"{tag}my"]]


_DATE_NUM = re.compile(r"(?<![\d.])(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)")
_DATE_ISO = re.compile(r"(?<![\d-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d-])")
# 2026-02 (month precision; also the canonical form itself)
_DATE_ISO_MONTH = re.compile(r"(?<![\d\-./])(\d{4})-(\d{2})(?![\d-]|[./]\d)")
# 4 сентября 2025 | «04» қыркүйек 2025 ж. | 4 қыркүйектегі 2025
_DATE_DMY = re.compile(rf"(?<!\d)(?P<day>\d{{1,2}})\s*{_month_re('a')}\s*(?P<year>\d{{4}})(?!\d)")
# 2025 жылғы 4 қыркүйек | 2026 жылғы 04 қыркүйектегі | 2025 ж. 31 желтоқсанға (дейін)
_DATE_YDM = re.compile(rf"(?<!\d)(\d{{4}})\s*{KZ_YEAR_WORD}\s*(\d{{1,2}})\s*{_month_re('b')}")
# февраль 2026 г. | в феврале 2026 года
_DATE_MY = re.compile(rf"(?<!\w){_month_re('c', 'ru_month_year')}\s*(?P<year>\d{{4}})(?!\d)")
# 2026 жылғы ақпан | 2026 жылдың ақпанында
_DATE_YM = re.compile(rf"(?<!\d)(\d{{4}})\s*{KZ_YEAR_WORD}\s*{_month_re('d', 'kz_month_year')}")

_DUR_KIND_ALT = _alt(p for prefixes in DURATION_KINDS.values() for p in prefixes)
_DURATION = re.compile(
    r"(?<![\d.,])(?P<num>\d+(?:[.,]\d+)?)(?!\d)\s*(?:\([^)\d]*\))?\s*"
    rf"(?P<kind>(?:{_DUR_KIND_ALT})\w*)?\s*"
    + "(?:"
    + "|".join(f"(?P<{u}>{pat})" for u, pat in DURATION_UNITS.items())
    + r")(?!\w)"
)
_DIGITS = re.compile(r"\d+")
_DUR_CANON = re.compile(r"^DUR:(\d+(?:\.\d+)?):([DWMY]):(calendar|working|unspecified)$")
_YEAR_DURATION_MAX_INT_DIGITS = 3  # "2026 года" / "2026 жылғы" is a calendar year


def _mk_date(y: int, m: int, d: int) -> str:
    """ISO date, or ``""`` for an impossible date (reported, never coerced)."""
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return ""


def _mk_month(y: int, m: int) -> str:
    """Month-precision ``YYYY-MM`` (no day is invented), or ``""`` if impossible."""
    return f"{y:04d}-{m:02d}" if 1 <= y <= 9999 and 1 <= m <= 12 else ""


Span = tuple[int, int, str]  # (start, end, canonical value; "" = invalid/ambiguous) in folded t


def _drop_contained(spans: list[Span]) -> list[Span]:
    """Drop a span lying strictly inside another one ("сентября 2025" inside "4 сентября 2025"),
    so a month-year reading never competes with the day date that contains it."""
    return [
        s
        for s in spans
        if not any(o[0] <= s[0] and s[1] <= o[1] and (o[0], o[1]) != (s[0], s[1]) for o in spans)
    ]


def _date_spans_all(t: str) -> list[Span]:
    """Every date-shaped span, including impossible dates (value ``""``)."""
    out: list[Span] = []
    for m in _DATE_NUM.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m[3]), int(m[2]), int(m[1]))))
    for m in _DATE_ISO.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m[1]), int(m[2]), int(m[3]))))
    for m in _DATE_ISO_MONTH.finditer(t):
        out.append((m.start(), m.end(), _mk_month(int(m[1]), int(m[2]))))
    for m in _DATE_DMY.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m["year"]), _month_no(m, "a"), int(m["day"]))))
    for m in _DATE_YDM.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m[1]), _month_no(m, "b"), int(m[2]))))
    for m in _DATE_MY.finditer(t):
        out.append((m.start(), m.end(), _mk_month(int(m["year"]), _month_no(m, "c"))))
    for m in _DATE_YM.finditer(t):
        out.append((m.start(), m.end(), _mk_month(int(m[1]), _month_no(m, "d"))))
    return _drop_contained(out)


def _date_spans(t: str) -> list[Span]:
    return [sp for sp in _date_spans_all(t) if sp[2]]


def _format_amount(num: str) -> str:
    return _format_decimal(Decimal(num.replace(",", ".")))


def _duration_readings(m: re.Match[str]) -> list[str]:
    """Canonical readings of one duration match: one value; two for an ambiguous number
    ("1,500 дней": decimal comma or thousands separator); none for a calendar year
    ("2026 года")."""
    unit = next(u for u in DURATION_UNITS if m[u])
    num = m["num"]
    integer, _, fraction = num.replace(",", ".").partition(".")
    if unit == "Y" and len(integer.lstrip("0") or "0") > _YEAR_DURATION_MAX_INT_DIGITS:
        return []
    q = m["kind"] or ""
    kind = next((k for k, pre in DURATION_KINDS.items() if q.startswith(pre)), "unspecified")
    if len(fraction) == 3 and len(integer) <= 3 and not integer.startswith("0"):
        thousands = _format_decimal(Decimal(integer + fraction))
        return [f"DUR:{_format_amount(num)}:{unit}:{kind}", f"DUR:{thousands}:{unit}:{kind}"]
    return [f"DUR:{_format_amount(num)}:{unit}:{kind}"]


def _duration_matches(t: str, dates: list[Span]) -> list[tuple[int, int, list[str]]]:
    """Durations in ``t`` that do not overlap a date span ("до 31 декабря 2026 года")."""
    out: list[tuple[int, int, list[str]]] = []
    for m in _DURATION.finditer(t):
        if any(m.start() < b and a < m.end() for a, b, _ in dates):
            continue
        readings = _duration_readings(m)
        if readings:
            out.append((m.start(), m.end(), readings))
    return out


def _duration_spans(t: str, dates: list[Span] | None = None) -> list[Span]:
    if dates is None:
        dates = _date_spans_all(t)
    return [(a, b, r[0] if len(r) == 1 else "") for a, b, r in _duration_matches(t, dates)]


def scan_dates(text: str) -> list[str]:
    """All valid dates in ``text``: ISO day dates and ``YYYY-MM`` month-precision dates."""
    return [sp[2] for sp in _date_spans(fold_text(text))]


def scan_durations(text: str) -> list[str]:
    """All durations in ``text`` as ``DUR:<n>:<D|W|M|Y>:<kind>`` strings (``n`` is an exact
    decimal). Lenient (RESEARCH_DESIGN §10): an ambiguous number yields both readings."""
    t = fold_text(text)
    return [r for _, _, rs in _duration_matches(t, _date_spans_all(t)) for r in rs]


def _single_complete_value(t: str, spans: list[Span]) -> str | None:
    """The one value expressed by ``spans`` if it is the *complete* numeric content of ``t``.

    Every digit run of the text must lie inside a matched span and all spans must express the
    same value. A range ("30-90 дней"), a second number or a date+duration mix therefore stays
    unnormalised (it compares as different), instead of one candidate being picked (§8.1).
    """
    values = {sp[2] for sp in spans}
    if len(values) != 1:
        return None
    for d in _DIGITS.finditer(t):
        if not any(a <= d.start() and d.end() <= b for a, b, _ in spans):
            return None
    return values.pop()


def _date_status(value: str) -> str:
    return "parsed_month" if len(value) == len("YYYY-MM") else "parsed"


def _classify_date(t: str) -> tuple[str | None, str]:
    """(canonical or None, parse status) of a folded date text."""
    spans = _date_spans_all(t)
    if not spans:
        return None, "unparsed"
    if any(not sp[2] for sp in spans):
        return None, "invalid_date"
    found = _single_complete_value(t, spans)
    return (found, _date_status(found)) if found is not None else (None, "unparsed")


def _canonical_duration(s: str) -> str | None:
    m = _DUR_CANON.match(s)
    if m is None:
        return None
    return f"DUR:{_format_amount(m[1])}:{m[2]}:{m[3]}"


def _classify_deadline(s: str) -> tuple[str | None, str]:
    """(canonical or None, parse status) of a base-cleaned deadline text."""
    canonical = _canonical_duration(s)
    if canonical is not None:
        return canonical, "parsed"
    if s.upper().startswith("DATE:"):
        inner, status = _classify_date(fold_text(s[5:]))
        return (f"DATE:{inner}", status) if inner is not None else (None, status)
    t = fold_text(s)
    dates = _date_spans_all(t)
    durs = _duration_spans(t, dates)
    if dates and not durs:
        inner, status = _classify_date(t)
        return (f"DATE:{inner}", status) if inner is not None else (None, status)
    if durs and not dates:
        if any(not sp[2] for sp in durs):
            return None, "ambiguous"
        found = _single_complete_value(t, durs)
        return (found, "parsed") if found is not None else (None, "unparsed")
    return None, "unparsed"


def norm_date(raw: str) -> str:
    found, _ = _classify_date(fold_text(raw))
    return found if found is not None else base_clean(raw)


def norm_deadline(raw: str) -> str:
    s = base_clean(raw)
    found, _ = _classify_deadline(s)
    return found if found is not None else s


def parse_status(field: str, raw: object) -> str:
    """Why a date/deadline value did or did not normalise (one of ``PARSE_STATUSES``).

    Reporting only: ``normalize`` keeps unparsed, invalid and ambiguous values as cleaned raw
    text (they compare as different, §8). Raises ``ValueError`` for other field kinds."""
    kind = FIELD_KINDS[field]
    if kind not in ("date", "deadline"):
        raise ValueError(f"parse_status is defined for date/deadline fields, not {field!r}")
    text = raw_to_text(raw)
    s = base_clean(text) if text is not None else ""
    if not s:
        return "empty"
    _, status = _classify_date(fold_text(s)) if kind == "date" else _classify_deadline(s)
    return status


# --- decimals / currency -----------------------------------------------------------------

_CUR_WORDS = sorted((a for a in CURRENCY_ALIASES if a.isalpha()), key=len, reverse=True)
_CUR_SYMBOLS = "".join(a for a in CURRENCY_ALIASES if not a.isalpha())
_CUR_STRIP = re.compile(
    rf"(?<!\w)(?:{'|'.join(map(re.escape, _CUR_WORDS))})(?!\w)\.?|[{re.escape(_CUR_SYMBOLS)}]"
)
_DEC_OK = re.compile(r"^-?\d+(?:\.\d+)?$")


def _format_decimal(d: Decimal) -> str:
    if d == 0:
        return "0"
    text = format(d, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _integer_digits(raw: str) -> str | None:
    if re.fullmatch(r"\d+", raw):
        return raw
    separators = {char for char in raw if not char.isdecimal()}
    if len(separators) != 1:
        return None
    separator = separators.pop()
    if separator not in " .,'":
        return None
    if not re.fullmatch(rf"\d{{1,3}}(?:{re.escape(separator)}\d{{3}})+", raw):
        return None
    return raw.replace(separator, "")


def parse_decimal(raw: str) -> str | None:
    """Canonical decimal string, or ``None`` if ``raw`` is not a plain number (§8.1)."""
    s = fold_text(raw)
    s = _CUR_STRIP.sub("", s).strip().replace("’", "'")
    s = re.sub(r"\s*([.,'])\s*", r"\1", s)
    sign = "-" if s.startswith("-") else ""
    s = s.removeprefix("-")
    decimal_mark = ""
    if "," in s and "." in s:
        decimal_mark = "," if s.rfind(",") > s.rfind(".") else "."
        if s.count(decimal_mark) != 1:
            return None
    elif s.count(",") == 1:
        decimal_mark = ","
    elif s.count(".") == 1:
        decimal_mark = "."
    integer, fraction = s.split(decimal_mark) if decimal_mark else (s, None)
    digits = _integer_digits(integer)
    if digits is None or (fraction is not None and not re.fullmatch(r"\d+", fraction)):
        return None
    s = sign + digits + ("." + fraction if fraction is not None else "")
    if not _DEC_OK.match(s):
        return None
    try:
        return _format_decimal(Decimal(s))
    except InvalidOperation:  # pragma: no cover - guarded by regex
        return None


def norm_decimal(raw: str) -> str:
    return parse_decimal(raw) or base_clean(raw)


def norm_currency(raw: str) -> str:
    key = fold_text(raw).replace(".", "").replace(" ", "")
    return CURRENCY_ALIASES.get(key, base_clean(raw).upper())


# --- parties -----------------------------------------------------------------------------

_FORM_SURFACES: list[tuple[str, str]] = sorted(
    ((surface, code) for code, surfaces in LEGAL_FORMS.items() for surface in surfaces),
    key=lambda t: len(t[0]),
    reverse=True,
)
_PUNCT_EDGES = " ,.;:()-"


def split_party(raw: str) -> tuple[str, str]:
    """``(legal_form_code, name_core)``; code is ``""`` when no legal form is detected."""
    s = fold_text(raw)
    code = ""
    for surface, c in _FORM_SURFACES:
        pre = re.match(rf"{re.escape(surface)}(?!\w)[\s,.\-]*", s)
        if pre:
            code, s = c, s[pre.end() :]
            break
        suf = re.search(rf"[\s,.\-]*(?<!\w){re.escape(surface)}$", s)
        if suf:
            code, s = c, s[: suf.start()]
            break
    core = re.sub(r"\s+", " ", s.strip(_PUNCT_EDGES))
    return code, core


_CANONICAL_PARTY = re.compile(r"^([A-Z]*)\|(.*)$", re.DOTALL)


def norm_party(raw: str) -> str:
    """Canonical ``CODE|core``. Idempotent: an already-canonical value is returned unchanged
    (only the core is re-folded), so gold stored in canonical form still matches."""
    m = _CANONICAL_PARTY.match(raw.strip())
    if m:
        core = re.sub(r"\s+", " ", fold_text(m.group(2)).strip(_PUNCT_EDGES))
        return f"{m.group(1)}|{core}" if (m.group(1) or core) else ""
    code, core = split_party(raw)
    return f"{code}|{core}" if (code or core) else ""


def party_core(form: str) -> str:
    """Folded name core of an accepted form given as ``CODE|core``, a surface name or a core."""
    m = _CANONICAL_PARTY.match(form.strip())
    if m:
        return re.sub(r"\s+", " ", fold_text(m.group(2)).strip(_PUNCT_EDGES))
    return split_party(form)[1]


def party_accepts(gold_canonical: str, accepted_forms: tuple[str, ...], predicted: str) -> bool:
    """§8.3: legal-form code equals the gold code AND the predicted core is the gold core or an
    accepted core. Accepted forms are cores (DATA_MODEL gold_label.accepted_forms), so they are
    compared with the predicted *core*, never with the whole ``CODE|core`` string."""
    if predicted == gold_canonical:
        return True
    gcode, _, gcore = gold_canonical.partition("|")
    pcode, _, pcore = predicted.partition("|")
    if pcode != gcode or not pcore:
        return False
    return pcore == gcore or pcore in {party_core(f) for f in accepted_forms}


# --- units / description -------------------------------------------------------------------


def unit_key(raw: str) -> str:
    return re.sub(r"[.\s\-]", "", fold_text(raw))


def norm_unit(raw: str) -> str:
    return UNIT_LEXICON.get(unit_key(raw), fold_text(raw))


def norm_description(raw: str) -> str:
    s = base_clean(raw).casefold().replace("ё", "е")
    return s.rstrip(_DESCRIPTION_TRAILING)


# --- dispatcher --------------------------------------------------------------------------

_NORMALIZERS: dict[str, Callable[[str], str]] = {
    "number_code": lambda s: norm_code(s, strip_trailing_dot=False),
    "number_code_dot": lambda s: norm_code(s, strip_trailing_dot=True),
    "date": norm_date,
    "deadline": norm_deadline,
    "decimal": norm_decimal,
    "currency": norm_currency,
    "party": norm_party,
    "unit": norm_unit,
    "description": norm_description,
}


def raw_to_text(raw: object) -> str | None:
    """Stringify a predicted JSON value; ``None`` stays ``None``."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        return str(raw).lower()
    if isinstance(raw, str):
        return raw
    if isinstance(raw, (int, float, Decimal)):
        return str(raw)
    return json.dumps(raw, ensure_ascii=False, sort_keys=True)


def normalize(field: str, raw: object) -> str | None:
    """``norm_f(raw)``; ``None`` if raw is null/absent or empty after normalisation."""
    kind = FIELD_KINDS[field]
    text = raw_to_text(raw)
    if text is None:
        return None
    if kind == "decimal" and isinstance(raw, (int, float, Decimal)) and not isinstance(raw, bool):
        try:
            return _format_decimal(Decimal(str(raw)))
        except InvalidOperation:
            return None
    if kind == "party" and isinstance(raw, dict):
        # Structured party output {"legal_form": ..., "name": ...} → "<form> <name>" surface.
        text = " ".join(str(raw.get(k) or "") for k in ("legal_form", "name")).strip()
    out = _NORMALIZERS[kind](text)
    return out or None
