"""Per-page plain text of a PDF for indexing (no DB, no embedding model).

Source choice (documented decision): page texts are NOT persisted by the processing pipeline, so
the index task re-extracts them. Text-layer pages cost milliseconds (PyMuPDF). OCR is re-run
only when the document has pages the pipeline flagged as scanned (``ocr=True``); it is the same
engine and settings as the processing run, so the text matches what the user saw. This runs in
the isolated child (``jobs.isolation`` target ``page_texts``), never in the embedding worker.

Bounded documents: the pipeline processes at most ``DEFAULT_MAX_PAGES`` pages (and a char / time
budget). Those *limit* errors are not extraction failures: the processed prefix is returned
together with a structured coverage reason (``limit_exceeded:pages`` ...) so the indexer can
publish it as explicitly partial instead of failing the whole document. Any other inspect /
text / OCR error still raises ``TextExtractionIncomplete``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from qurylys.document_processing import pipeline

_REASON_RE = re.compile(r"^[a-z0-9_]{1,40}(:[a-z0-9_]{1,40}){0,2}$")


def safe_reason(value: object) -> str | None:
    """A stable reason code (no free text), or None. Used for diagnostics that may be stored."""
    return value if isinstance(value, str) and _REASON_RE.fullmatch(value) else None


class TextExtractionIncomplete(RuntimeError):
    """Text extraction failed (not merely bounded); ``reason`` is a safe code, no document text."""

    def __init__(self, reason: str = "text_incomplete") -> None:
        super().__init__("Document text extraction incomplete")
        self.reason = reason


@dataclass(frozen=True)
class PageTextResult:
    pages: tuple[tuple[int, str], ...]
    partial_reason: str | None = None  # e.g. "limit_exceeded:pages"; None = complete
    processed_pages: int | None = None
    total_pages: int | None = None

    def coverage_note(self) -> str | None:
        """Structured, document-text-free note, e.g. ``partial:limit_exceeded:pages:500/1270``."""
        if self.partial_reason is None:
            return None
        note = f"partial:{self.partial_reason}"
        if self.processed_pages is not None and self.total_pages is not None:
            note += f":{self.processed_pages}/{self.total_pages}"
        return note

    def to_wire(self) -> dict[str, Any]:
        return {
            "pages": self.pages,
            "partial_reason": self.partial_reason,
            "processed_pages": self.processed_pages,
            "total_pages": self.total_pages,
        }

    @classmethod
    def from_wire(cls, raw: Any) -> PageTextResult:
        if not isinstance(raw, dict):
            raise ValueError("malformed page text result")
        pages = tuple((int(n), str(t)) for n, t in raw["pages"])
        reason = safe_reason(raw.get("partial_reason"))
        return cls(pages, reason, raw.get("processed_pages"), raw.get("total_pages"))


# (stage, error_type) of bounded-input conditions -> reason code
_LIMIT_REASONS: dict[tuple[str, str], str] = {
    ("inspect", "PageLimitExceeded"): "limit_exceeded:pages",
    ("inspect", "limit_exceeded"): "limit_exceeded:time",
    ("text_extraction", "limit_exceeded"): "limit_exceeded:text",
    ("ocr", "limit_exceeded"): "limit_exceeded:ocr_time",
    # One page exceeded its OCR timeout: the other pages are fine, so publish them as explicitly
    # partial instead of dropping a long scan from search. Missing engine / engine failure
    # (ocr_unavailable, ocr_failed) still fail the document.
    ("ocr", "ocr_timeout"): "page_skipped:ocr_timeout",
}

# (stage, error_type) of quality notes: the page text WAS produced (only its reliability is in
# doubt, surfaced to reviewers as field flags), so the page is indexed and coverage is complete.
_QUALITY_NOTES: frozenset[tuple[str, str]] = frozenset({("ocr", "ocr_low_quality")})


def pdf_page_texts_covered(path: str | Path, *, ocr: bool) -> PageTextResult:
    result = pipeline.run(path, enable_ocr=ocr)
    # The processing pipeline preserves partial pages instead of raising. Publishing pages of a
    # *failed* extraction as a complete generation would garbage-collect valid old chunks, so
    # only the known limit conditions are accepted (and reported as partial).
    # Contract-field rule errors do not invalidate page text; coverage errors do.
    if result.status == pipeline.PipelineStatus.FAILED:
        raise TextExtractionIncomplete("text_incomplete:pipeline_failed")
    reasons: list[str] = []
    for error in result.errors:
        if error.stage not in {"inspect", "text_extraction", "ocr"}:
            continue
        if (error.stage, error.error_type) in _QUALITY_NOTES:
            continue
        reason = _LIMIT_REASONS.get((error.stage, error.error_type))
        if reason is None:
            raise TextExtractionIncomplete(f"text_incomplete:{error.stage}")
        if reason not in reasons:
            reasons.append(reason)
    out: list[tuple[int, str]] = []
    for page in result.pages:  # OCR pages have their blocks replaced by OCR blocks
        text = "\n".join(b.text for b in page.blocks).strip()
        if text:
            out.append((page.page_no, text))
    total = result.inspection.page_count if result.inspection is not None else None
    return PageTextResult(
        tuple(out),
        ",".join(reasons) if reasons else None,
        len(result.pages) if reasons else None,
        total if reasons else None,
    )


def pdf_page_texts(path: str | Path, *, ocr: bool) -> tuple[tuple[int, str], ...]:
    """Pages only (coverage dropped); prefer ``pdf_page_texts_covered``."""
    return pdf_page_texts_covered(path, ocr=ocr).pages
