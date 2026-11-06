"""Locale-aware number parsing for BoQ cells. Decimal only, never float."""

# ruff: noqa: RUF001

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

_SEPARATORS = re.compile(r"[\s'’]+")  # \s covers NBSP, narrow NBSP and thin space
_CURRENCY_TAIL = re.compile(r"\s*(?:тенге|теңге|тг\.?|тнг\.?|₸|kzt)$", re.IGNORECASE)
_GROUP_HEAD = re.compile(r"\d{1,3}")
_GROUP_MID = re.compile(r"\d{3}")
_GROUP_LAST = re.compile(r"\d{3}(?:[.,]\d+)?")
_NUMBER_LIKE = re.compile(r"[-−–(]?\d[\d.,]*\)?")
_EMPTY = {"", "-", "–", "—", "−", "/"}


@dataclass(frozen=True)
class ParsedNumber:
    """``empty``: the cell holds no value (blank or a dash); ``value`` None otherwise means the
    text is not a number. ``ambiguous``: a single '.' or ',' followed by exactly three digits
    ("1.250") could be a thousands group or a decimal mark; it is read as decimal and flagged."""

    value: Decimal | None
    empty: bool = False
    ambiguous: bool = False
    multi_value: bool = False  # several separate numbers in one cell ("10 20"): never merged


def _join_groups(s: str) -> tuple[str | None, bool]:
    """Join a whitespace-grouped number ("1 234 567,5"). Returns (joined, multi_value): groups
    must be 1-3 digits followed by groups of exactly 3 (the last may carry a decimal part);
    anything else made of numbers is several values, never one."""
    parts = _SEPARATORS.split(s)
    if len(parts) == 1:
        return s, False
    sign = ""
    first = parts[0]
    if first[:1] in "-−–":
        sign, first = "-", first[1:]
    paren = first.startswith("(")
    if paren:
        first = first[1:]
    last = parts[-1]
    close = last.endswith(")")
    if close:
        last = last[:-1]
    middle = parts[1:-1]
    ok = (
        _GROUP_HEAD.fullmatch(first) is not None
        and all(_GROUP_MID.fullmatch(p) for p in middle)
        and _GROUP_LAST.fullmatch(last) is not None
    )
    if ok:
        joined = first + "".join(middle) + last
        return ("(" if paren else "") + sign + joined + (")" if close else ""), False
    return None, all(_NUMBER_LIKE.fullmatch(p) for p in parts)


def parse_number(raw: str | None) -> ParsedNumber:
    if raw is None:
        return ParsedNumber(None, empty=True)
    s = _CURRENCY_TAIL.sub("", raw.strip())
    s = s.strip()
    if s in _EMPTY:
        return ParsedNumber(None, empty=True)
    joined, multi = _join_groups(s)
    if joined is None:
        return ParsedNumber(None, multi_value=multi)
    s = joined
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


# Column precision of boq_line (db/models.py): quantity/unit_price NUMERIC(20,6), line_total
# NUMERIC(20,4). Values are checked against it before binding; nothing is clamped or rounded.
NUMERIC_PRECISION: dict[str, tuple[int, int]] = {
    "quantity": (20, 6),
    "unit_price": (20, 6),
    "line_total": (20, 4),
}


def _digits(value: Decimal) -> tuple[int, int]:
    """(integer digits, fractional digits) of a finite Decimal, ignoring trailing zeros."""
    _, digits, exp = value.as_tuple()
    assert isinstance(exp, int)
    ds = list(digits)
    while ds and ds[-1] == 0 and exp < 0:
        ds.pop()
        exp += 1
    if not ds or ds == [0]:
        return 0, 0
    return max(len(ds) + exp, 0), max(-exp, 0)


def in_numeric_range(value: Decimal, precision: int, scale: int) -> bool:
    """True when ``value`` is finite and its integer part fits NUMERIC(precision, scale); the
    database would otherwise raise a DataError for it. Extra fractional digits are not an
    overflow (see :func:`fits_numeric`)."""
    return value.is_finite() and _digits(value)[0] <= precision - scale


def fits_numeric(value: Decimal, precision: int, scale: int) -> bool:
    """True when ``value`` is stored exactly by NUMERIC(precision, scale): in range and at most
    ``scale`` fractional digits (more are rounded by the database)."""
    return in_numeric_range(value, precision, scale) and _digits(value)[1] <= scale
