"""Pure normalizers for dates and amounts (RU/KZ)."""
# ruff: noqa: RUF001, RUF003

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext

RU_MONTHS = {
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6,
    "июля": 7, "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
}  # fmt: skip
KK_MONTHS = {
    "қаңтар": 1, "ақпан": 2, "наурыз": 3, "сәуір": 4, "мамыр": 5, "маусым": 6,
    "шілде": 7, "тамыз": 8, "қыркүйек": 9, "қазан": 10, "қараша": 11, "желтоқсан": 12,
}  # fmt: skip
MONTHS = {**RU_MONTHS, **KK_MONTHS}
# Kazakh months take case/possessive suffixes (наурызы, наурыздың, қыркүйегі, қаңтардан ...);
# the stem is matched, followed by up to 6 letters. Russian months are exact (genitive).
_KK_STEMS = {("қыркүйе" if k == "қыркүйек" else k): v for k, v in KK_MONTHS.items()}
_LETTERS = "а-яёәіңғүұқөһ"
_MONTH_ALT = (
    "|".join(sorted(RU_MONTHS, key=len, reverse=True))
    + "|(?:"
    + "|".join(sorted(_KK_STEMS, key=len, reverse=True))
    + rf")[{_LETTERS}]{{0,6}}"
)


def month_number(token: str) -> int | None:
    t = token.lower()
    if t in RU_MONTHS:
        return RU_MONTHS[t]
    for stem, num in _KK_STEMS.items():
        if t.startswith(stem) and len(t) - len(stem) <= 6:
            return num
    return None


_Q_OPEN = "«\"“„'"
_Q_CLOSE = "»\"”“'"

# Digits must not touch the token: no partial matches of longer digit runs (115.03.2025,
# 15.03.20250, 1.15.03.2025).
_ND = r"(?<!\d)(?<!\d\.)"
NUMERIC_DATE = rf"{_ND}(?P<nd>\d{{1,2}})\.(?P<nm>\d{{1,2}})\.(?P<ny>\d{{4}})(?!\d)"
# «15» марта 2025 г.  |  15 наурыз 2025 ж.
TEXT_DATE_DMY = (
    rf"{_ND}[{_Q_OPEN}]?\s*(?P<td>\d{{1,2}})\s*[{_Q_CLOSE}]?\s*(?P<tm>{_MONTH_ALT})\s+"
    r"(?P<ty>\d{4})(?!\d)(?:\s*(?:года|жылы|жылғы|г\.?|ж\.?))?"
)
# 2025 жылғы «15» наурыз  |  2025 жылдың 15 наурызы
TEXT_DATE_YDM = (
    r"(?<!\d)(?P<ky>\d{4})\s*(?:жылғы|жылдың|жылы|ж\.)\s*"
    rf"[{_Q_OPEN}]?\s*(?P<kd>\d{{1,2}})(?!\d)\s*[{_Q_CLOSE}]?\s*(?P<km>{_MONTH_ALT})"
)
DATE_RE = re.compile(rf"(?:{NUMERIC_DATE})|(?:{TEXT_DATE_YDM})|(?:{TEXT_DATE_DMY})", re.IGNORECASE)


def _month(token: str) -> int:
    n = month_number(token)
    if n is None:
        raise KeyError(token)
    return n


def date_from_match(m: re.Match[str]) -> date | None:
    """Build a valid date from a DATE_RE match, else None (e.g. 31.02.2025)."""
    g = m.groupdict()
    try:
        if g["nd"]:
            return date(int(g["ny"]), int(g["nm"]), int(g["nd"]))
        if g["td"]:
            return date(int(g["ty"]), _month(g["tm"]), int(g["td"]))
        return date(int(g["ky"]), _month(g["km"]), int(g["kd"]))
    except (ValueError, KeyError):
        return None


def parse_date(text: str) -> date | None:
    for m in DATE_RE.finditer(text.replace("\u00a0", " ")):
        d = date_from_match(m)
        if d is not None:
            return d
    return None


_AMOUNT_CLEAN = re.compile(r"[\s\u00a0\u202f\u2009']")


def parse_amount(raw: str) -> Decimal | None:
    """Parse '1 250 000,00' / '1,250,000.50' / '1.250.000' / '1250000' into a Decimal.

    Rules: whitespace/NBSP/apostrophes are grouping. If both ',' and '.' occur, the last one is
    the decimal mark. A lone separator is decimal when followed by 1-2 digits at the end, else
    grouping (so '1.250' is read as 1250; genuinely ambiguous input should be reviewed).
    A repeated separator is always grouping. Returns None if unparseable.
    """
    s = _AMOUNT_CLEAN.sub("", raw)
    if not s or not re.fullmatch(r"\d[\d.,]*", s):
        return None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        grp = "." if dec == "," else ","
        s = s.replace(grp, "").replace(dec, ".")
    else:
        sep = "," if "," in s else "." if "." in s else ""
        if sep:
            if s.count(sep) > 1:
                s = s.replace(sep, "")
            else:
                tail = s.split(sep)[1]
                s = s.replace(sep, ".") if len(tail) in (1, 2) else s.replace(sep, "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


AMOUNT_MULTIPLIERS: dict[str, int] = {
    "тыс": 10**3, "тысяча": 10**3, "тысячи": 10**3, "тысяч": 10**3, "мың": 10**3,
    "млн": 10**6, "миллион": 10**6, "миллиона": 10**6, "миллионов": 10**6,
    "млрд": 10**9, "миллиард": 10**9, "миллиарда": 10**9, "миллиардов": 10**9,
}  # fmt: skip
# Magnitude words that exist but are not supported: the amount must be rejected, not guessed.
UNSUPPORTED_MULTIPLIERS = frozenset({"трлн", "триллион", "триллиона", "триллионов", "трл"})


def apply_multiplier(value: Decimal, word: str) -> Decimal | None:
    """``value`` times the named magnitude (млн, тыс., мың ...); None if unknown."""
    factor = AMOUNT_MULTIPLIERS.get(word.lower().rstrip("."))
    if factor is None:
        return None
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, len(value.as_tuple().digits) + 40)
        return value * factor


def format_decimal(value: Decimal) -> str:
    """Decimal as a plain string; at most 2 fractional digits are padded to exactly 2."""
    exp = value.as_tuple().exponent
    if isinstance(exp, int) and -exp <= 2:
        with localcontext() as ctx:  # default precision 28 would overflow on huge amounts
            ctx.prec = max(ctx.prec, len(value.as_tuple().digits) + 10)
            value = value.quantize(Decimal("0.01"))
    return format(value, "f")
