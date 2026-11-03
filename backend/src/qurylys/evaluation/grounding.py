# ruff: noqa: RUF001
"""Grounding heuristic for the ``hallucinated`` category (RESEARCH_DESIGN §10 row 6).

``Cand_f(text)`` is the set of values the frozen scanner for f's value type finds in the
condition's input text; for string-valued fields the test is a normalised substring test with
length >= 2. This is a heuristic (and described as such); scanners are deliberately lenient
(they may admit spurious candidates, never miss a present value).
"""

from __future__ import annotations

import re

from qurylys.evaluation.normalize import (
    CURRENCY_ALIASES,
    FIELD_KINDS,
    UNIT_LEXICON,
    fold_text,
    normalize,
    parse_decimal,
    scan_dates,
    scan_durations,
    unit_key,
)

GROUNDING_VERSION = "1.1.0"  # 1.1.0: unit tokens stripped of edge punctuation ("м2;")
MIN_SUBSTRING_LEN = 2

_NUMBER_TOKEN = re.compile(r"\d[\d '’.,]*\d|\d")
_WORD_TOKEN = re.compile(r"[\w$₸₽€]+")
_CODE_TOKEN = re.compile(r"[^\s,;()]+")


def _scan_numbers(text: str) -> set[str]:
    out: set[str] = set()
    for tok in _NUMBER_TOKEN.findall(fold_text(text)):
        for piece in (tok, *tok.split()):
            parsed = parse_decimal(piece)
            if parsed is not None:
                out.add(parsed)
    return out


def _scan_currency(text: str) -> set[str]:
    return {
        CURRENCY_ALIASES[w] for w in _WORD_TOKEN.findall(fold_text(text)) if w in CURRENCY_ALIASES
    }


def _scan_codes(text: str, field: str) -> set[str]:
    out: set[str] = set()
    for tok in _CODE_TOKEN.findall(fold_text(text)):
        norm = normalize(field, tok)
        if norm:
            out.add(norm)
    return out


def _scan_units(text: str) -> set[str]:
    toks = [t.strip(",;:()[]|") for t in fold_text(text).split()]
    out: set[str] = set()
    for i in range(len(toks)):
        for width in (1, 2, 3):
            if i + width <= len(toks):
                code = UNIT_LEXICON.get(unit_key("".join(toks[i : i + width])))
                if code:
                    out.add(code)
    return out


class GroundingIndex:
    """Lazy per-text cache of ``Cand_f`` sets."""

    def __init__(self, text: str) -> None:
        self.text = text
        self._folded = fold_text(text)
        self._cache: dict[str, set[str]] = {}

    def candidates(self, field: str) -> set[str]:
        kind = FIELD_KINDS[field]
        if field in self._cache:
            return self._cache[field]
        cand: set[str]
        if kind == "date":
            cand = set(scan_dates(self.text))
        elif kind == "deadline":
            cand = {f"DATE:{d}" for d in scan_dates(self.text)} | set(scan_durations(self.text))
        elif kind == "decimal":
            cand = _scan_numbers(self.text)
        elif kind == "currency":
            cand = _scan_currency(self.text)
        elif kind in ("number_code", "number_code_dot"):
            cand = _scan_codes(self.text, field)
        elif kind == "unit":
            cand = _scan_units(self.text)
        else:
            cand = set()
        self._cache[field] = cand
        return cand

    def is_grounded(self, field: str, predicted_canonical: str) -> bool:
        """Is the normalised prediction supported by the input text?"""
        kind = FIELD_KINDS[field]
        if kind == "party":
            core = predicted_canonical.split("|", 1)[-1]
            return len(core) >= MIN_SUBSTRING_LEN and core in self._folded
        if kind == "description":
            return (
                len(predicted_canonical) >= MIN_SUBSTRING_LEN
                and predicted_canonical in self._folded
            )
        if predicted_canonical in self.candidates(field):
            return True
        if kind == "unit":  # unknown units are kept as raw text: substring rule
            return (
                len(predicted_canonical) >= MIN_SUBSTRING_LEN
                and predicted_canonical in self._folded
            )
        return False
