"""Deterministic post-normalization of model output, using the rule extractor's own lexicon.

Normalization, not invention: a value is rewritten only when the WHOLE string is a recognised
surface form of the same thing (``15.03.2025``, ``теңге``, ``до 31.12.2025 г.``, ``18,6 млн``).
Anything else is returned unchanged and the strict validators in ``locate`` decide. Invalid
calendar dates (``2025-03-00``, ``31.02.2025``) are never repaired.
"""

# ruff: noqa: RUF001, RUF002
from __future__ import annotations

import re

from qurylys.extraction.rules.contract import _CURRENCIES, FLAGS
from qurylys.extraction.rules.normalize import (
    DATE_RE,
    apply_multiplier,
    date_from_match,
    format_decimal,
    parse_amount,
)

_DATE_SUFFIX = re.compile(r"\s*(?:года|жылы|жылғы|г\.?|ж\.?)\s*$", FLAGS)
_DEADLINE_PREFIX = re.compile(r"^\s*(?:не\s+позднее|не\s+позже|до|по)\s+", FLAGS)
_DEADLINE_SUFFIX = re.compile(r"\s+дейін\s*$", FLAGS)
_PLAIN_DECIMAL = re.compile(r"\d+(?:\.\d+)?")
_CUR_ALT = "|".join(p for p, _ in _CURRENCIES)
_CUR_AT_END = re.compile(rf"\s*(?<!\w)(?:{_CUR_ALT})\s*$", FLAGS)
_AMOUNT_SHAPE = re.compile(r"(?P<num>\d[\d\s  .,']*?)\s*(?P<w>[^\W\d_]+\.?)?", FLAGS)


def _iso_date(text: str) -> str | None:
    """ISO date for a single recognised date expression, else None (also if not a real date)."""
    t = text.replace(" ", " ").strip()
    for cand in (t, _DATE_SUFFIX.sub("", t)):
        m = DATE_RE.fullmatch(cand)
        if m:
            d = date_from_match(m)
            return d.isoformat() if d else None
    return None


def normalize_date(value: str) -> str:
    return _iso_date(value) or value


def normalize_currency(value: str) -> str:
    v = value.strip()
    for pattern, code in _CURRENCIES:
        if re.fullmatch(pattern, v, FLAGS) or re.fullmatch(pattern, v.rstrip("."), FLAGS):
            return code
    return value


def normalize_amount(value: str) -> str:
    v = value.strip()
    if _PLAIN_DECIMAL.fullmatch(v):
        return value
    v = _CUR_AT_END.sub("", v)
    m = _AMOUNT_SHAPE.fullmatch(v)
    if not m:
        return value
    num = parse_amount(m.group("num"))
    if num is None:
        return value
    word = m.group("w")
    if word:
        scaled = apply_multiplier(num, word)
        if scaled is None:
            return value  # unknown word: leave it to the validator, do not guess
        num = scaled
    return format_decimal(num)


def normalize_deadline(value: str) -> str:
    t = _DEADLINE_SUFFIX.sub("", _DEADLINE_PREFIX.sub("", value.strip(), count=1))
    return _iso_date(t) or value


def prenormalize(value_type: str, value: str) -> str:
    """Rewrite `value` to the form the validators expect when that is unambiguous."""
    if value_type == "date":
        return normalize_date(value)
    if value_type == "currency":
        return normalize_currency(value)
    if value_type == "decimal":
        return normalize_amount(value)
    if value_type == "deadline":
        return normalize_deadline(value)
    return value
