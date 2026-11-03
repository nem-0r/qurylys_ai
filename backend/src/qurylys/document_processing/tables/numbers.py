"""Locale-aware number parsing for BoQ cells. Decimal only, never float."""

# ruff: noqa: RUF001

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

_GROUP_CHARS = re.compile(r"[\s   ']")
_CURRENCY_TAIL = re.compile(r"(?:тенге|теңге|тг\.?|₸|kzt)$", re.IGNORECASE)
_EMPTY = {"", "-", "–", "—", "−", "/"}


@dataclass(frozen=True)
class ParsedNumber:
    """``empty``: the cell holds no value (blank or a dash); ``value`` None otherwise means the
    text is not a number. ``ambiguous``: a single '.' or ',' followed by exactly three digits
    ("1.250") could be a thousands group or a decimal mark; it is read as decimal and flagged."""

    value: Decimal | None
    empty: bool = False
    ambiguous: bool = False


def parse_number(raw: str | None) -> ParsedNumber:
    if raw is None:
        return ParsedNumber(None, empty=True)
    s = _GROUP_CHARS.sub("", raw.replace("\n", ""))
    s = _CURRENCY_TAIL.sub("", s)
    if s in _EMPTY:
        return ParsedNumber(None, empty=True)
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    elif s[:1] in "-−–":
        negative, s = True, s[1:]
    if not re.fullmatch(r"\d[\d.,]*", s):
        return ParsedNumber(None)
    ambiguous = False
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        grp = "." if dec == "," else ","
        if s.count(dec) > 1 or s.rfind(grp) > s.rfind(dec):
            return ParsedNumber(None)
        s = s.replace(grp, "").replace(dec, ".")
    else:
        sep = "," if "," in s else "." if "." in s else ""
        if sep:
            if s.count(sep) > 1:
                parts = s.split(sep)
                if not all(len(p) == 3 for p in parts[1:]):
                    return ParsedNumber(None)  # '1.2.3' / '1,23,456': not a valid grouping
                s = "".join(parts)
            else:
                head, tail = s.split(sep)
                if not head or not tail:
                    return ParsedNumber(None)
                if len(tail) == 3 and len(head) <= 3:
                    ambiguous = True
                s = f"{head}.{tail}"
    try:
        value = Decimal(s)
    except InvalidOperation:
        return ParsedNumber(None)
    return ParsedNumber(-value if negative else value, ambiguous=ambiguous)
