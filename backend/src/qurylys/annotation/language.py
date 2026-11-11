"""Deterministic language classification for score breakdowns (no model, no I/O).

Evidence-page language applies the same rule as ``retrieval.chunking.detect_language`` (re-stated
here because the architecture forbids annotation -> retrieval; a unit test pins parity):
Kazakh-only letters are >= 1.5% of the page's Cyrillic letters -> ``kk``; other Cyrillic text
of >= 20 letters -> ``ru``; anything shorter or non-Cyrillic -> ``und``. A page that mixes
both languages is therefore ``kk`` as soon as the Kazakh share crosses the threshold (bilingual
contract pages are not split).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

from qurylys.db.models import Document

PAGE_LANGUAGE_RULE_VERSION = "page-lang-v1"
KK_LETTER_SHARE_THRESHOLD = 0.015
MIN_CYRILLIC_LETTERS = 20
UND = "und"
DOCUMENT_LANGUAGES = ("ru", "kk", "mixed", UND)
EVIDENCE_LANGUAGES = ("ru", "kk", UND)

# (document, needs_ocr) -> {page_no: page text}; may raise when the original is unreadable.
PageTextLoader = Callable[[Document, bool], Mapping[int, str]]


_KK_ONLY = frozenset("әғқңөұүһӘҒҚҢӨҰҮҺіІӛҥҧ")
_CYR = re.compile(r"[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІіӛҥҧ]")  # noqa: RUF001


def classify_page(text: str) -> str:
    """ru | kk | und for one page of text."""
    letters = _CYR.findall(text)
    if len(letters) < MIN_CYRILLIC_LETTERS:
        return UND
    kk = sum(1 for c in letters if c in _KK_ONLY)
    return "kk" if kk / len(letters) >= KK_LETTER_SHARE_THRESHOLD else "ru"


def document_language_bucket(value: str | None) -> str:
    """Document.language (ru|kk|mixed|unknown) -> ru|kk|mixed|und."""
    return value if value in ("ru", "kk", "mixed") else UND


def rule_description() -> dict[str, Any]:
    return {
        "version": PAGE_LANGUAGE_RULE_VERSION,
        "rule": "kk if Kazakh-only letters >= threshold share of Cyrillic letters; "
        "ru if other Cyrillic with >= min letters; else und",
        "kk_letter_share_threshold": KK_LETTER_SHARE_THRESHOLD,
        "min_cyrillic_letters": MIN_CYRILLIC_LETTERS,
        "source": "page text re-extracted from the stored original (not persisted); "
        "OCR is used only when the extraction run used it",
        "no_evidence_page": UND,
    }
