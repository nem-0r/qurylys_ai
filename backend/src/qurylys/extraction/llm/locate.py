"""Validate/normalize an LLM-returned value and find it in the page text.

The model never supplies positions. A value is "located" only when it can be found in the
text of a page (verbatim after whitespace/quote/case folding, or by parsed equality for dates,
amounts, currencies and durations) AND that span maps to at least one text span with a bbox.
Otherwise the value is kept as "unlocated"; no bbox is ever invented.
"""

# ruff: noqa: RUF001
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from qurylys.extraction.rules.contract import (
    _CURRENCIES,
    _WORD_TAIL,
    DURATION_RE,
    FLAGS,
    ORG,
    TOKEN_RE,
)
from qurylys.extraction.rules.normalize import (
    AMOUNT_MULTIPLIERS,
    DATE_RE,
    UNSUPPORTED_MULTIPLIERS,
    apply_multiplier,
    date_from_match,
    format_decimal,
    parse_amount,
)
from qurylys.extraction.rules.text import PageText

Normalized = str | dict[str, Any]


class InvalidValue(Exception):
    """The returned value does not fit the field's type; the field stays not_found."""


@dataclass(frozen=True)
class Span:
    page: PageText
    start: int
    end: int

    @property
    def text(self) -> str:
        return self.page.text[self.start : self.end]


@dataclass(frozen=True)
class Parsed:
    raw: str
    normalized: Normalized


_QUOTES = str.maketrans({"«": '"', "»": '"', "“": '"', "”": '"', "„": '"'})


def fold(text: str) -> tuple[str, list[int]]:
    """Case/quote/whitespace-folded text and, per folded char, its offset in the original."""
    out: list[str] = []
    idx: list[int] = []
    prev_space = True  # drops leading whitespace
    for i, ch in enumerate(text):
        if ch.isspace():
            if not prev_space:
                out.append(" ")
                idx.append(i)
            prev_space = True
            continue
        prev_space = False
        c = ch.translate(_QUOTES).lower()
        out.append(c if len(c) == 1 else ch)
        idx.append(i)
    while out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


def find_verbatim(pages: Sequence[PageText], needle: str) -> Span | None:
    fneedle, _ = fold(needle)
    if len(fneedle) < 2:
        return None
    for page in pages:
        ftext, idx = fold(page.text)
        pos = ftext.find(fneedle)
        if pos >= 0:
            return Span(page, idx[pos], idx[pos + len(fneedle) - 1] + 1)
    return None


# ----------------------------------------------------------------------------- per type


def _parse_string(value: str) -> Parsed:
    v = re.sub(r"^(?:№|N[oо]\.?)\s*", "", value.strip())
    if not v or len(v) > 64 or "\n" in v:
        raise InvalidValue("contract_number_shape")
    return Parsed(v, v)


def _parse_date(value: str) -> tuple[Parsed, date]:
    try:
        d = date.fromisoformat(value.strip())
    except ValueError:
        raise InvalidValue("not_iso_date") from None
    if not 1990 <= d.year <= 2100:
        raise InvalidValue("date_out_of_range")
    return Parsed(value.strip(), d.isoformat()), d


# extracted_field.normalized_decimal is NUMERIC(20, 4): reject the field, never the whole result.
_DB_SCALE = 4
_DB_LIMIT = Decimal(10) ** (20 - _DB_SCALE)


def _parse_decimal(value: str) -> tuple[Parsed, Decimal]:
    v = value.strip()
    if not re.fullmatch(r"\d+(?:\.\d+)?", v):
        raise InvalidValue("not_plain_decimal")
    try:
        d = Decimal(v)
    except InvalidOperation:
        raise InvalidValue("not_plain_decimal") from None
    if d <= 0:
        raise InvalidValue("non_positive_amount")
    if d != d.quantize(Decimal(1).scaleb(-_DB_SCALE)):
        raise InvalidValue("amount_scale_exceeded")
    if d >= _DB_LIMIT:
        raise InvalidValue("amount_out_of_range")
    return Parsed(v, format_decimal(d)), d


def _parse_party(value: str) -> Parsed:
    m = re.fullmatch(ORG, value.strip(), FLAGS)
    if not m:
        raise InvalidValue("party_without_legal_form")
    form = (m.group("form") or m.group("form2")).upper()
    name = (m.group("name") or m.group("name2")).strip()
    return Parsed(m.group("org"), {"legal_form": form, "name": name})


def _parse_currency(value: str) -> Parsed:
    v = value.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", v):
        raise InvalidValue("not_iso_currency")
    return Parsed(v, v)


def duration_unit(q: str | None, u: str) -> str:
    """Same mapping as the deadline rule (extraction/rules/contract.py)."""
    q = (q or "").lower()
    u = u.lower()
    if u.startswith(("месяц", "ай")):
        return "month"
    if u.startswith(("год", "лет", "жыл")):
        return "year"
    if q.startswith(("рабоч", "жұмыс")):
        return "working_day"
    if q.startswith(("календарн", "күнтізбелік")):
        return "calendar_day"
    return "day"


_EN_UNITS = {
    "day": "day", "days": "day", "month": "month", "months": "month",
    "year": "year", "years": "year",
}  # fmt: skip
_EN_DURATION = re.compile(
    r"(?P<n>\d{1,4})\s*(?P<q>calendar|working)?\s*(?P<u>days?|months?|years?)\b", re.IGNORECASE
)


def _parse_deadline(value: str) -> tuple[Parsed, date | dict[str, Any]]:
    v = value.strip()
    try:
        _, d = _parse_date(v)
        return Parsed(v, {"kind": "date", "date": d.isoformat()}), d
    except InvalidValue:
        pass
    m = _EN_DURATION.fullmatch(v)
    if m:
        unit = _EN_UNITS[m.group("u").lower()]
        if unit == "day" and m.group("q"):
            unit = "working_day" if m.group("q").lower() == "working" else "calendar_day"
        n = int(m.group("n"))
    else:
        rm = DURATION_RE.fullmatch(v)
        if not rm:
            raise InvalidValue("unparseable_deadline")
        unit = duration_unit(rm.group("q"), rm.group("u"))
        n = int(rm.group("n"))
    if n <= 0:
        raise InvalidValue("non_positive_duration")
    norm = {"kind": "duration", "amount": n, "unit": unit}
    return Parsed(v, norm), norm


# ----------------------------------------------------------------------------- locating


def _locate_date(pages: Sequence[PageText], d: date) -> Span | None:
    for page in pages:
        for m in DATE_RE.finditer(page.text):
            if date_from_match(m) == d:
                return Span(page, m.start(), m.end())
    return None


def _locate_amount(pages: Sequence[PageText], d: Decimal) -> Span | None:
    for page in pages:
        for m in TOKEN_RE.finditer(page.text):
            value = parse_amount(m.group(0))
            if value is None:
                continue
            end = m.end()
            wm = _WORD_TAIL.match(page.text, end)
            if wm:
                word = wm.group("w").lower()
                if word in UNSUPPORTED_MULTIPLIERS:
                    continue
                if word in AMOUNT_MULTIPLIERS:
                    # same reading as the rule extractor: a magnitude word scales the number,
                    # so the bare mantissa is never evidence for the unscaled value
                    scaled = apply_multiplier(value, word)
                    if scaled is None:
                        continue
                    value, end = scaled, wm.end()
            if value == d:
                return Span(page, m.start(), end)
    return None


def _locate_currency(pages: Sequence[PageText], code: str) -> Span | None:
    patterns = [p for p, c in _CURRENCIES if c == code] or [re.escape(code)]
    rx = re.compile(rf"(?<!\w)(?:{'|'.join(patterns)})(?!\w)", FLAGS)
    for page in pages:
        m = rx.search(page.text)
        if m:
            return Span(page, m.start(), m.end())
    return None


def _locate_duration(pages: Sequence[PageText], norm: dict[str, Any]) -> Span | None:
    for page in pages:
        for m in DURATION_RE.finditer(page.text):
            if (
                int(m.group("n")) == norm["amount"]
                and duration_unit(m.group("q"), m.group("u")) == norm["unit"]
            ):
                return Span(page, m.start(), m.end())
    return None


@dataclass(frozen=True)
class Resolved:
    """A validated value and, when found, where it is in the text."""

    parsed: Parsed
    span: Span | None


def resolve(field_name: str, value_type: str, value: str, pages: Sequence[PageText]) -> Resolved:
    """Raises InvalidValue. `span` None means unlocated."""
    span: Span | None
    if value_type == "date":
        parsed, d = _parse_date(value)
        span = _locate_date(pages, d)
    elif value_type == "decimal":
        parsed, dec = _parse_decimal(value)
        span = _locate_amount(pages, dec)  # full numeric token only, no substring fallback
    elif value_type == "currency":
        parsed = _parse_currency(value)
        span = _locate_currency(pages, str(parsed.normalized))
    elif value_type == "party":
        parsed = _parse_party(value)
        span = find_verbatim(pages, parsed.raw)
    elif value_type == "deadline":
        parsed, norm = _parse_deadline(value)
        if isinstance(norm, date):
            span = _locate_date(pages, norm)
        else:
            assert isinstance(norm, dict)
            span = _locate_duration(pages, norm)
    else:
        parsed = _parse_string(value)
        span = find_verbatim(pages, parsed.raw)
    if span is not None:
        t = span.text
        lead = len(t) - len(t.lstrip())
        span = Span(span.page, span.start + lead, span.start + len(t.rstrip()))
        if span.start >= span.end or span.page.bbox_for(span.start, span.end) is None:
            span = None  # text found but no geometry: unlocated, never a guessed bbox
        else:
            parsed = Parsed(span.text.strip() or parsed.raw, parsed.normalized)
    return Resolved(parsed, span)
