"""Pure normalizers for dates and amounts (RU/KZ)."""
# ruff: noqa: RUF001, RUF003

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

RU_MONTHS = {
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6,
    "июля": 7, "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
}  # fmt: skip
KK_MONTHS = {
    "қаңтар": 1, "ақпан": 2, "наурыз": 3, "сәуір": 4, "мамыр": 5, "маусым": 6,
    "шілде": 7, "тамыз": 8, "қыркүйек": 9, "қазан": 10, "қараша": 11, "желтоқсан": 12,
}  # fmt: skip
MONTHS = {**RU_MONTHS, **KK_MONTHS}
_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))

_Q_OPEN = "«\"“„'"
_Q_CLOSE = "»\"”“'"

NUMERIC_DATE = r"(?P<nd>\d{1,2})\.(?P<nm>\d{1,2})\.(?P<ny>\d{4})"
# «15» марта 2025 г.  |  15 наурыз 2025 ж.
TEXT_DATE_DMY = (
    rf"[{_Q_OPEN}]?\s*(?P<td>\d{{1,2}})\s*[{_Q_CLOSE}]?\s*(?P<tm>{_MONTH_ALT})\s+"
    r"(?P<ty>\d{4})(?:\s*(?:года|жылы|жылғы|г\.?|ж\.?))?"
)
# 2025 жылғы «15» наурыз
TEXT_DATE_YDM = (
    r"(?P<ky>\d{4})\s*(?:жылғы|жылы|ж\.)\s*"
    rf"[{_Q_OPEN}]?\s*(?P<kd>\d{{1,2}})\s*[{_Q_CLOSE}]?\s*(?P<km>{_MONTH_ALT})"
)
DATE_RE = re.compile(rf"(?:{NUMERIC_DATE})|(?:{TEXT_DATE_YDM})|(?:{TEXT_DATE_DMY})", re.IGNORECASE)


def date_from_match(m: re.Match[str]) -> date | None:
    """Build a valid date from a DATE_RE match, else None (e.g. 31.02.2025)."""
    g = m.groupdict()
    try:
        if g["nd"]:
            return date(int(g["ny"]), int(g["nm"]), int(g["nd"]))
        if g["td"]:
            return date(int(g["ty"]), MONTHS[g["tm"].lower()], int(g["td"]))
        return date(int(g["ky"]), MONTHS[g["km"].lower()], int(g["kd"]))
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


def format_decimal(value: Decimal) -> str:
    """Decimal as a plain string; at most 2 fractional digits are padded to exactly 2."""
    if -value.as_tuple().exponent <= 2:  # type: ignore[operator]
        value = value.quantize(Decimal("0.01"))
    return format(value, "f")
