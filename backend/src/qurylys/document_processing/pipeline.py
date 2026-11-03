"""Document processing pipeline: inspection -> text extraction -> rule extraction.

No database access. Each stage is timed with ``time.perf_counter``; stage/page errors are
collected and partial results are preserved (docs/SYSTEM_ARCHITECTURE.md partial-failure policy).
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

import time
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field

from qurylys.document_processing import pdf
from qurylys.extraction.models import ExtractedField
from qurylys.extraction.rules.contract import extract_contract_fields
from qurylys.extraction.rules.text import PageText

DEFAULT_MAX_PAGES = 500
# Wall-clock budget for the whole document, checked between pages (finding #1). Future
# hardening: run in an isolated process with hard CPU/memory limits.
MAX_SECONDS_PER_DOC = 120.0


class PipelineStatus(StrEnum):
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


class StageError(BaseModel):
    stage: str
    page_no: int | None = None
    error_type: str
    message: str


class PageBlocks(BaseModel):
    """Extracted blocks of one page."""

    page_no: int
    blocks: list[pdf.TextBlock]


class PipelineResult(BaseModel):
    status: PipelineStatus
    inspection: pdf.PdfInspection | None = None
    pages: list[PageBlocks] = Field(default_factory=list)
    fields: list[ExtractedField] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    errors: list[StageError] = Field(default_factory=list)
    ocr_candidate_pages: list[int] = Field(
        default_factory=list, description="Pages that look scanned (need OCR, W3)"
    )


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 3)


def run(pdf_path: str | Path, max_pages: int = DEFAULT_MAX_PAGES) -> PipelineResult:
    """Run the pipeline. Never raises for document problems; they land in ``errors``."""
    result = PipelineResult(status=PipelineStatus.FAILED)

    started = time.monotonic()
    deadline = started + MAX_SECONDS_PER_DOC

    t0 = time.perf_counter()
    try:
        # max_pages is applied from doc.page_count before any per-page work.
        result.inspection = pdf.inspect_pdf(pdf_path, max_pages=max_pages, deadline=deadline)
    except pdf.PdfError as exc:
        result.errors.append(StageError(stage="inspect", error_type=type(exc).__name__,
                                        message=str(exc)))  # fmt: skip
        result.timings_ms["inspect"] = _ms(t0)
        return result
    result.timings_ms["inspect"] = _ms(t0)
    insp = result.inspection

    result.ocr_candidate_pages = [p.page_no for p in insp.pages if p.probable_scanned]
    if insp.page_count > max_pages:
        result.errors.append(StageError(
            stage="inspect", error_type="PageLimitExceeded",
            message=f"{insp.page_count} pages; only first {max_pages} processed"))  # fmt: skip
    elif insp.truncated:
        result.errors.append(StageError(
            stage="inspect", error_type="limit_exceeded",
            message=f"time budget of {MAX_SECONDS_PER_DOC}s exhausted in inspection"))  # fmt: skip
    for issue in insp.page_issues:
        result.errors.append(StageError(stage="inspect", page_no=issue.page_no,
                                        error_type=issue.error_type,
                                        message=issue.message))  # fmt: skip

    t0 = time.perf_counter()
    page_texts: list[PageText] = []
    chars_total = 0
    try:
        with pdf.open_pdf(pdf_path) as doc:
            for info in insp.pages:
                if chars_total >= pdf.MAX_CHARS_PER_DOC:
                    result.errors.append(StageError(
                        stage="text_extraction", page_no=info.page_no,
                        error_type="limit_exceeded",
                        message=f"document text exceeds {pdf.MAX_CHARS_PER_DOC} characters; "
                                "remaining pages skipped"))  # fmt: skip
                    break
                if time.monotonic() > deadline:
                    result.errors.append(StageError(
                        stage="text_extraction", page_no=info.page_no,
                        error_type="limit_exceeded",
                        message=f"time budget of {MAX_SECONDS_PER_DOC}s exhausted; "
                                "remaining pages skipped"))  # fmt: skip
                    break
                try:
                    page = doc.load_page(info.page_no - 1)
                    blocks = pdf.extract_blocks_from_page(page, info.page_no)
                except pdf.PdfLimitError as exc:
                    blocks = exc.partial
                    result.errors.append(StageError(stage="text_extraction",
                                                    page_no=info.page_no,
                                                    error_type="limit_exceeded",
                                                    message=str(exc)))  # fmt: skip
                except Exception as exc:  # per-page isolation; recorded, not swallowed
                    result.errors.append(StageError(stage="text_extraction",
                                                    page_no=info.page_no,
                                                    error_type=type(exc).__name__,
                                                    message=str(exc)))  # fmt: skip
                    continue
                chars_total += sum(len(b.text) for b in blocks)
                result.pages.append(PageBlocks(page_no=info.page_no, blocks=blocks))
                page_texts.append(
                    PageText.from_blocks(info.page_no, info.width, info.height, blocks)
                )
    except pdf.PdfError as exc:
        result.errors.append(StageError(stage="text_extraction", error_type=type(exc).__name__,
                                        message=str(exc)))  # fmt: skip
    except pdf._MUPDF_ERRORS as exc:
        result.errors.append(StageError(stage="text_extraction", error_type="PdfCorruptError",
                                        message=str(exc)))  # fmt: skip
    result.timings_ms["text_extraction"] = _ms(t0)

    t0 = time.perf_counter()
    try:
        result.fields = extract_contract_fields(page_texts)
    except Exception as exc:
        result.errors.append(StageError(stage="rules", error_type=type(exc).__name__,
                                        message=str(exc)))  # fmt: skip
    result.timings_ms["rules"] = _ms(t0)

    result.status = (
        PipelineStatus.PARTIALLY_COMPLETED if result.errors else PipelineStatus.COMPLETED
    )
    return result
