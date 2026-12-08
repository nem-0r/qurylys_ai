# ruff: noqa: RUF001
"""Grounding heuristic for the ``hallucinated`` category (RESEARCH_DESIGN §10 row 6).

``Cand_f(text)`` is the set of values the frozen scanner for f's value type finds in the
condition's input text; for string-valued fields the test is a normalised substring test with
length >= 2. This is a heuristic (and described as such); scanners are deliberately lenient
(they may admit spurious candidates, never miss a present value).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from qurylys.evaluation.normalize import (
    CURRENCY_ALIASES,
    FIELD_KINDS,
    UNIT_LEXICON,
    fold_text,
    normalize,
    parse_decimal,
    party_core,
    scan_dates,
    scan_durations,
    unit_key,
)

GROUNDING_VERSION = "1.2.0"
# 1.1.0: unit tokens stripped of edge punctuation ("м2;").
# 1.2.0: a non-canonical value (an accepted form as printed, e.g. "8,5 ай" or a KZ party name
#        with its legal form) is normalised before the scanner lookup; accepted-form grounding
#        helpers for the gold-in-every-condition invariant (canonical must still be found in
#        the source-language text).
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
        """Is the normalised prediction supported by the input text?

        A value that is not in canonical form (an accepted form as printed) is normalised with
        the frozen ``norm_f`` first; canonical values are unaffected (``norm_f`` is idempotent).
        """
        kind = FIELD_KINDS[field]
        if kind == "party":
            core = (
                predicted_canonical.split("|", 1)[-1]
                if "|" in predicted_canonical
                else party_core(predicted_canonical)
            )
            return len(core) >= MIN_SUBSTRING_LEN and core in self._folded
        if kind == "description":
            return (
                len(predicted_canonical) >= MIN_SUBSTRING_LEN
                and predicted_canonical in self._folded
            )
        cand = self.candidates(field)
        if predicted_canonical in cand:
            return True
        renormalised = normalize(field, predicted_canonical)
        if renormalised is not None and renormalised in cand:
            return True
        if kind == "unit":  # unknown units are kept as raw text: substring rule
            return (
                len(predicted_canonical) >= MIN_SUBSTRING_LEN
                and predicted_canonical in self._folded
            )
        return False


def _form_grounded(index: GroundingIndex, field: str, form: str) -> bool:
    """One accepted form (a party core, ``CODE|core``, a surface name or a printed value)."""
    if not form.strip():
        return False
    if FIELD_KINDS[field] == "party":
        return index.is_grounded(field, f"|{party_core(form)}")
    return index.is_grounded(field, form)


def grounded_with_forms(
    index: GroundingIndex, field: str, canonical: str, accepted_forms: Iterable[str] = ()
) -> bool:
    """The gold value or ANY of its accepted forms is found by the frozen scanner in this text.

    For condition texts that are not the source-language text (e.g. an official KZ half that
    translates the party name). Use ``gold_condition_issues`` for the full invariant, which
    additionally requires the canonical value itself in the source text."""
    if index.is_grounded(field, canonical):
        return True
    return any(_form_grounded(index, field, f) for f in accepted_forms)


def gold_condition_issues(
    field: str,
    canonical: str,
    accepted_forms: Iterable[str],
    texts: Mapping[str, str],
    source_condition: str,
) -> list[str]:
    """Gold-in-every-condition invariant (RD 5.1 invariant 1) for one resolved gold value.

    ``texts`` is {condition: text}. The canonical value itself must be grounded in the
    ``source_condition`` text (accepted forms do NOT satisfy that: they are alternatives, not
    evidence that the gold value was read from the source). In every other condition the
    canonical value OR any accepted form must be grounded. Returns human-readable issues; an
    absent source text is itself an issue (never silently skipped)."""
    forms = tuple(accepted_forms)
    out: list[str] = []
    if source_condition not in texts:
        out.append(f"{source_condition}: source text missing for gold {field}={canonical!r}")
    elif not GroundingIndex(texts[source_condition]).is_grounded(field, canonical):
        out.append(
            f"{source_condition}: gold {field}={canonical!r} not found in the source text "
            "(accepted forms are not evidence for the source)"
        )
    for cond in sorted(texts):
        if cond == source_condition:
            continue
        if not grounded_with_forms(GroundingIndex(texts[cond]), field, canonical, forms):
            out.append(f"{cond}: gold {field}={canonical!r} (or an accepted form) not found")
    return out
