"""Conservative title matching on page one; no models, filenames or numeric confidence."""

# ruff: noqa: RUF001
import re
from typing import Any

from qurylys.core.textnorm import Keyword, Vocab, repair_string

VERSION = "package-title-2"
PATTERNS = {
    "contract": re.compile(r"^\s*(?:договор|шарт|contract)\b", re.I),
    "boq": re.compile(
        r"^\s*(?:ведомость\s+об[ъь][её]м(?:ов|а)?|жұмыс\s+көлем(?:дері|інің)?|bill\s+of\s+quantities)\b",
        re.I,
    ),
    "drawing": re.compile(r"^\s*(?:черт[её]ж|сызба|drawing)\b", re.I),
    "specification": re.compile(r"^\s*(?:спецификация|specification)\b", re.I),
}

# Title words for the tolerant retry (look-alike letters, OCR damage, letter-spaced titles). The
# title is anchored by its position: the first words of one of the first lines of page one.
_TITLE_WORDS = (
    "договор", "шарт", "ведомость", "объем", "объём", "жұмыс", "көлем", "чертеж", "чертёж",
    "сызба", "спецификация",
)  # fmt: skip
_TITLE_VOCAB = Vocab(Keyword((w,), "title", "line_start") for w in _TITLE_WORDS)


def _tolerant_matches(blocks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Title matches on a repaired reading of the first lines. Only used when no line matched
    exactly; the evidence keeps the ORIGINAL line text and records ``match``."""
    for mode in ("folded", "fuzzy"):
        found: dict[str, dict[str, Any]] = {}
        for block in blocks:
            for line in str(block.get("text", "")).splitlines()[:8]:
                fixed, flag = repair_string(line, _TITLE_VOCAB, mode)
                if flag is None:
                    continue
                for kind, pattern in PATTERNS.items():
                    if pattern.search(fixed):
                        found.setdefault(
                            kind,
                            {**block, "source": "page_text", "text": line[:300], "match": flag},
                        )
        if found:
            return found
    return {}


def classify(blocks: list[dict[str, Any]], declared: str) -> dict[str, Any]:
    matches: dict[str, dict[str, Any]] = {}
    for block in blocks:
        for line in str(block.get("text", "")).splitlines()[:8]:
            for kind, pattern in PATTERNS.items():
                if pattern.search(line):
                    matches.setdefault(kind, {**block, "source": "page_text", "text": line[:300]})
    if not matches:
        matches = _tolerant_matches(blocks)
    if len(matches) > 1:
        return {
            "classification": "unknown",
            "status": "unclassified",
            "reason": "ambiguous_title",
            "evidence": list(matches.values()),
        }
    if matches:
        kind = next(iter(matches))
        if declared in {"contract", "boq"} and declared != kind:
            return {
                "classification": "unknown",
                "status": "unclassified",
                "reason": "declared_title_conflict",
                "evidence": [matches[kind], {"source": "declared_type", "value": declared}],
            }
        return {
            "classification": kind,
            "status": "classified",
            "reason": "title_match",
            "evidence": [matches[kind]],
        }
    if declared in {"contract", "boq"}:
        return {
            "classification": declared,
            "status": "classified",
            "reason": "user_declared",
            "evidence": [{"source": "declared_type", "value": declared}],
        }
    return {
        "classification": "unknown",
        "status": "unclassified",
        "reason": "no_title_match",
        "evidence": [],
    }
