"""Locale-aware number parsing for BoQ cells. Decimal only, never float."""

# ruff: noqa: RUF001

from __future__ import annotations

import re
from collections.abc import Iterable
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
                # "0,089" is never a grouping: a thousands group cannot follow a lone zero
                if len(tail) == 3 and len(head) <= 3 and not head.startswith("0"):
                    ambiguous = True
                s = f"{head}.{tail}"
    try:
        value = Decimal(s)
    except InvalidOperation:
        return ParsedNumber(None)
    return ParsedNumber(-value if negative else value, ambiguous=ambiguous)


# Unambiguous evidence needed before a document-wide grouping style resolves "938,460".
GROUP_STYLE_MIN_EVIDENCE = 3


def _separator_votes(raw: str) -> tuple[str | None, str | None]:
    """(group separator, decimal mark) a single numeric cell proves, or None for each.

    "2,750,432" proves ',' groups; "1,234.5" proves ',' groups and '.' decimals; "0,25" or
    "1234,567" prove ',' decimals; "938,460" (one separator, three digits, head <= 3 digits)
    proves nothing."""
    s = _CURRENCY_TAIL.sub("", raw.strip()).strip()
    joined, _multi = _join_groups(s)
    if joined is None:
        return None, None
    s = joined.strip("()").lstrip("-−–")
    if not re.fullmatch(r"\d[\d.,]*", s):
        return None, None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        grp = "." if dec == "," else ","
        if s.count(dec) > 1 or s.rfind(grp) > s.rfind(dec):
            return None, None
        return grp, dec
    sep = "," if "," in s else "." if "." in s else ""
    if not sep:
        return None, None
    parts = s.split(sep)
    if len(parts) > 2:
        return (sep, None) if all(len(x) == 3 for x in parts[1:]) else (None, None)
    head, tail = parts
    if not head or not tail:
        return None, None
    if len(tail) == 3 and len(head) <= 3 and not head.startswith("0"):
        return None, None  # the ambiguous case itself
    return None, sep


def proven_decimal_marks(raws: Iterable[str]) -> frozenset[str]:
    """The marks (',' / '.') some numeric cell of the document uses as a decimal mark."""
    return frozenset(d for raw in raws if raw for _g, d in [_separator_votes(raw)] if d)


def infer_decimal_mark(raws: Iterable[str]) -> str | None:
    """',' or '.' when a document's numeric cells use it as a decimal mark at least
    ``GROUP_STYLE_MIN_EVIDENCE`` times and NEVER as a thousands separator (its thousands are
    grouped by spaces, or not at all): an ambiguous "6,912" of that document is 6.912. The
    mirror of :func:`infer_group_separator`; one contrary cell keeps every value ambiguous."""
    group = {",": 0, ".": 0}
    decimal = {",": 0, ".": 0}
    for raw in raws:
        if not raw:
            continue
        g, d = _separator_votes(raw)
        if g:
            group[g] += 1
        if d:
            decimal[d] += 1
    styles = [
        sep for sep in (",", ".") if group[sep] == 0 and decimal[sep] >= GROUP_STYLE_MIN_EVIDENCE
    ]
    return styles[0] if len(styles) == 1 else None


def infer_group_separator(raws: Iterable[str]) -> str | None:
    """',' or '.' when a document's numeric cells NEVER use it as a decimal mark and either use
    it as a thousands separator, or the other mark as the decimal mark, at least
    ``GROUP_STYLE_MIN_EVIDENCE`` times; otherwise None.

    Deterministic and conservative: one contrary cell keeps every ambiguous value ambiguous."""
    group = {",": 0, ".": 0}
    decimal = {",": 0, ".": 0}
    for raw in raws:
        if not raw:
            continue
        g, d = _separator_votes(raw)
        if g:
            group[g] += 1
        if d:
            decimal[d] += 1
    # A mark proves to be grouping by grouped uses ("2,750,432"), or because the document
    # writes its decimals with the other mark ("0.3068", "15.1688") and never with this one.
    other = {",": ".", ".": ","}
    styles = [
        sep
        for sep in (",", ".")
        if decimal[sep] == 0
        and (
            group[sep] >= GROUP_STYLE_MIN_EVIDENCE
            or decimal[other[sep]] >= GROUP_STYLE_MIN_EVIDENCE
        )
    ]
    return styles[0] if len(styles) == 1 else None


def resolve_grouped(raw: str | None, group_separator: str) -> Decimal | None:
    """The value of an ambiguous cell ("938,460") read with ``group_separator`` as a thousands
    separator, or None when the cell is not that ambiguous shape."""
    p = parse_number(raw)
    if not p.ambiguous or raw is None:
        return None
    s = _CURRENCY_TAIL.sub("", raw.strip()).strip()
    negative = (s.startswith("(") and s.endswith(")")) or s[:1] in "-−–"
    s = s.strip("()").lstrip("-−–")
    if s.count(group_separator) != 1:
        return None
    head, tail = s.split(group_separator)
    if not (head.isdigit() and tail.isdigit() and len(tail) == 3 and len(head) <= 3):
        return None
    value = Decimal(head + tail)
    return -value if negative else value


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
