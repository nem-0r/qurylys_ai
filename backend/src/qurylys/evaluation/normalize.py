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
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

from qurylys.evaluation import codehash

NORMALIZATION_VERSION = "1.3.0"
# 1.1.0: idempotent party canonical form, structured party input.
# 1.2.0: dates/deadlines must be one complete value (every digit inside the matched date or
#        duration; ranges and date+duration mixes stay raw); English duration words;
#        party accepted-core comparison (8.3); hash covers this file's source (15.2).
# 1.3.0: decimal canonicalization preserves every digit independent of Decimal context;
#        reject malformed thousands grouping instead of merging it into another value.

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

# §8.1 currency -> ISO 4217. Keys are casefolded, without dots.
CURRENCY_ALIASES: dict[str, str] = {
    "тенге": "KZT", "теңге": "KZT", "тг": "KZT", "тнг": "KZT", "₸": "KZT", "kzt": "KZT",
    "руб": "RUB", "рубль": "RUB", "рубля": "RUB", "рублей": "RUB", "rub": "RUB", "₽": "RUB",
    "usd": "USD", "$": "USD", "доллар": "USD", "доллара": "USD", "долларов": "USD",
    "доллары": "USD", "eur": "EUR", "€": "EUR", "евро": "EUR",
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
}  # fmt: skip

# §8.1 customer / contractor legal forms (casefolded surface forms) -> code.
LEGAL_FORMS: dict[str, tuple[str, ...]] = {
    "LLP": ("тоо", "жшс", "llp", "товарищество с ограниченной ответственностью",
            "жауапкершілігі шектеулі серіктестік"),
    "JSC": ("ао", "ақ", "jsc", "акционерное общество", "акционерлік қоғам"),
    "IE": ("ип", "жк", "ie", "индивидуальный предприниматель", "жеке кәсіпкер"),
    "GU": ("гу", "мм", "государственное учреждение", "мемлекеттік мекеме"),
    "RGP": ("ргп", "рмк", "республиканское государственное предприятие",
            "республикалық мемлекеттік кәсіпорын"),
    "GKP": ("гкп", "мкк", "государственное коммунальное предприятие",
            "мемлекеттік коммуналдық кәсіпорын"),
    "GKKP": ("гккп", "мкқк", "государственное коммунальное казенное предприятие",
             "мемлекеттік коммуналдық қазыналық кәсіпорын"),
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
    "contract_date": ("two-digit years", "dates in words", "day/month swaps"),
    "completion_deadline": (
        "duration <-> date conversion",
        "numbers in words only",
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

_MONTH_ALT = "|".join(re.escape(m) for m in sorted(MONTHS, key=len, reverse=True))
_DATE_NUM = re.compile(r"(?<![\d.])(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)")
_DATE_ISO = re.compile(r"(?<![\d-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d-])")
_DATE_RU = re.compile(rf"(?<!\d)(\d{{1,2}})\s*({_MONTH_ALT})(?!\w)\s*(\d{{4}})(?!\d)")
_DATE_KZ = re.compile(rf"(?<!\d)(\d{{4}})\s*жыл\w*\s*(\d{{1,2}})\s*({_MONTH_ALT})(?!\w)")
_DURATION = re.compile(
    r"(?<![\d.])(\d+)\s*(?:\([^)\d]*\))?\s*"
    r"(календарн\w*|рабоч\w*|күнтізбелік|жұмыс|calendar|working|business)?\s*"
    r"(?:(дн\w*|день|дня|күн\w*|days?)|(мес\w*|ай\w*|months?))(?!\w)"
)
_DIGITS = re.compile(r"\d+")
_DUR_CANON = re.compile(r"^DUR:\d+:[DM]:(?:calendar|working|unspecified)$")


def _mk_date(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


Span = tuple[int, int, str]  # (start, end, canonical value) in the folded text


def _date_spans(t: str) -> list[Span]:
    out: list[Span] = []
    for m in _DATE_NUM.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m[3]), int(m[2]), int(m[1])) or ""))
    for m in _DATE_ISO.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m[1]), int(m[2]), int(m[3])) or ""))
    for m in _DATE_RU.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m[3]), MONTHS[m[2]], int(m[1])) or ""))
    for m in _DATE_KZ.finditer(t):
        out.append((m.start(), m.end(), _mk_date(int(m[1]), MONTHS[m[3]], int(m[2])) or ""))
    return [sp for sp in out if sp[2]]


def _duration_spans(t: str) -> list[Span]:
    out: list[Span] = []
    for m in _DURATION.finditer(t):
        unit = "D" if m[3] else "M"
        q = m[2] or ""
        kind = (
            "calendar"
            if q.startswith(("календарн", "күнтізбелік", "calendar"))
            else "working"
            if q.startswith(("рабоч", "жұмыс", "working", "business"))
            else "unspecified"
        )
        out.append((m.start(), m.end(), f"DUR:{int(m[1])}:{unit}:{kind}"))
    return out


def scan_dates(text: str) -> list[str]:
    """All valid dates found in ``text`` as ISO strings (document order per pattern)."""
    return [sp[2] for sp in _date_spans(fold_text(text))]


def scan_durations(text: str) -> list[str]:
    """All durations in ``text`` as ``DUR:<n>:<D|M>:<kind>`` strings."""
    return [sp[2] for sp in _duration_spans(fold_text(text))]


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


def norm_date(raw: str) -> str:
    t = fold_text(raw)
    found = _single_complete_value(t, _date_spans(t))
    return found if found is not None else base_clean(raw)


def norm_deadline(raw: str) -> str:
    s = base_clean(raw)
    if _DUR_CANON.match(s):
        return s
    if s.upper().startswith("DATE:"):
        inner = norm_date(s[5:])
        return f"DATE:{inner}" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", inner) else s
    t = fold_text(s)
    dates, durs = _date_spans(t), _duration_spans(t)
    if dates and not durs:
        found = _single_complete_value(t, dates)
        return f"DATE:{found}" if found is not None else s
    if durs and not dates:
        found = _single_complete_value(t, durs)
        return found if found is not None else s
    return s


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
