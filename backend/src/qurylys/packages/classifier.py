"""Conservative title matching on page one; no models, filenames or numeric confidence."""

# ruff: noqa: RUF001
import re
from typing import Any

VERSION = "package-title-1"
PATTERNS = {
    "contract": re.compile(r"^\s*(?:договор|шарт|contract)\b", re.I),
    "boq": re.compile(
        r"^\s*(?:ведомость\s+об[ъь][её]м(?:ов|а)?|жұмыс\s+көлем(?:дері|інің)?|bill\s+of\s+quantities)\b",
        re.I,
    ),
    "drawing": re.compile(r"^\s*(?:черт[её]ж|сызба|drawing)\b", re.I),
    "specification": re.compile(r"^\s*(?:спецификация|specification)\b", re.I),
}


def classify(blocks: list[dict[str, Any]], declared: str) -> dict[str, Any]:
    matches: dict[str, dict[str, Any]] = {}
    for block in blocks:
        for line in str(block.get("text", "")).splitlines()[:8]:
            for kind, pattern in PATTERNS.items():
                if pattern.search(line):
                    matches.setdefault(kind, {**block, "source": "page_text", "text": line[:300]})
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
