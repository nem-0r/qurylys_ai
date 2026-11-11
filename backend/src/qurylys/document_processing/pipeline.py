"""Document processing pipeline: inspection -> text extraction -> rule extraction.

No database access. Each stage is timed with ``time.perf_counter``; stage/page errors are
collected and partial results are preserved (docs/SYSTEM_ARCHITECTURE.md partial-failure policy).
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

import time
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from qurylys.document_processing import cancel, pdf
from qurylys.document_processing.ocr.base import OcrEngine, OcrError, OcrUnavailableError
from qurylys.document_processing.ocr.boxes import OcrWordBox, ocr_page_to_word_boxes
from qurylys.document_processing.ocr.convert import ocr_page_to_blocks
from qurylys.document_processing.ocr.page_ocr import ocr_page_best
from qurylys.document_processing.ocr.tesseract import TesseractCli
from qurylys.extraction.models import Evidence, ExtractedField
from qurylys.extraction.rules.contract import extract_contract_fields
from qurylys.extraction.rules.text import PageText

DEFAULT_MAX_PAGES = 500
# Wall-clock budget for the whole document, checked between pages (finding #1). The worker also
# runs the pipeline in a supervised child with hard CPU/memory/wall limits (jobs/isolation.py).
MAX_SECONDS_PER_DOC = 120.0
DEFAULT_OCR_DPI = 300
DEFAULT_OCR_LANGS: tuple[str, ...] = ("kk", "ru", "en")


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
    ocr_pages: list[int] = Field(
        default_factory=list, description="Pages whose text came from OCR (blocks replaced)"
    )
    ocr_engine: str | None = None
    ocr_page_ms: dict[int, float] = Field(default_factory=dict)
    ocr_word_boxes: dict[int, list[OcrWordBox]] = Field(
        default_factory=dict,
        description="Per OCR page word boxes (PDF points) with engine confidence, for tables",
    )
    ocr_page_meta: dict[int, dict[str, Any]] = Field(
        default_factory=dict,
        description="Per OCR page: rotation applied (clockwise degrees, 0/90/180/270), skew, "
        "winning preprocessing variant, quality score components, trials. Boxes in "
        "ocr_word_boxes/evidence are already mapped back to the ORIGINAL page.",
    )
    ocr_low_quality_pages: list[int] = Field(
        default_factory=list, description="OCR pages whose best variant scored below the gate"
    )
    ocr_mean_confidence: dict[int, float] = Field(
        default_factory=dict,
        description="Per OCR page mean word confidence, engine-native and UNCALIBRATED",
    )


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 3)


def _run_ocr(
    pdf_path: str | Path,
    insp: pdf.PdfInspection,
    result: PipelineResult,
    page_texts: list[PageText],
    *,
    engine: OcrEngine,
    langs: Sequence[str],
    dpi: float,
    deskew: bool,
    binarize_image: bool,
    force: bool,
    deadline: float,
    should_cancel: cancel.CancelCheck | None = None,
) -> None:
    """OCR stage: scanned / text-less pages -> blocks, replacing that page's entry in
    ``result.pages`` and ``page_texts``. Page errors are recorded and the page keeps its
    (empty) text-layer entry; ``OcrUnavailableError`` aborts the stage once."""
    targets = [p for p in insp.pages if force or p.probable_scanned or not p.has_text_layer]
    if not targets:
        return
    t0 = time.perf_counter()
    result.ocr_engine = engine.name
    try:
        for info in targets:
            cancel.raise_if_cancelled(should_cancel)
            if time.monotonic() > deadline:
                result.errors.append(StageError(
                    stage="ocr", page_no=info.page_no, error_type="limit_exceeded",
                    message=f"time budget of {MAX_SECONDS_PER_DOC}s exhausted; "
                            "remaining pages not OCRed"))  # fmt: skip
                break
            t_page = time.perf_counter()
            try:
                eff_dpi = pdf.clamp_dpi(dpi, info.width, info.height)
                png = pdf.render_page(pdf_path, info.page_no, eff_dpi)
                outcome = ocr_page_best(
                    png, engine, langs, deskew=deskew, binarize_image=binarize_image,
                    deadline=deadline,
                )  # fmt: skip
                ocr_page = outcome.page
                blocks = ocr_page_to_blocks(ocr_page, info.page_no, eff_dpi, outcome.mapper)
                boxes = ocr_page_to_word_boxes(ocr_page, eff_dpi, outcome.mapper)
            except OcrUnavailableError as exc:
                result.errors.append(StageError(stage="ocr", page_no=info.page_no,
                                                error_type="ocr_unavailable",
                                                message=str(exc)))  # fmt: skip
                break
            except OcrError as exc:
                result.errors.append(StageError(stage="ocr", page_no=info.page_no,
                                                error_type=exc.error_type,
                                                message=str(exc)))  # fmt: skip
                continue
            except Exception as exc:  # per-page isolation; recorded, not swallowed
                result.errors.append(StageError(stage="ocr", page_no=info.page_no,
                                                error_type=type(exc).__name__,
                                                message=str(exc)))  # fmt: skip
                continue
            result.ocr_page_ms[info.page_no] = _ms(t_page)
            confs = [w.confidence for w in ocr_page.words if w.confidence is not None]
            if confs:
                result.ocr_mean_confidence[info.page_no] = round(sum(confs) / len(confs), 2)
            result.ocr_pages.append(info.page_no)
            result.ocr_page_meta[info.page_no] = outcome.metadata()
            if outcome.low_quality:
                result.ocr_low_quality_pages.append(info.page_no)
                result.errors.append(StageError(
                    stage="ocr", page_no=info.page_no, error_type="ocr_low_quality",
                    message=f"OCR quality score {outcome.quality.score:.2f} < gate after "
                            f"{len(outcome.trials)} variant(s) (best: {outcome.variant}, "
                            f"rotation {outcome.rotation_deg} deg); "
                            "text on this page is unreliable"))  # fmt: skip
            result.ocr_word_boxes[info.page_no] = boxes
            new_text = PageText.from_blocks(info.page_no, info.width, info.height, blocks)
            replaced = False
            for pb in result.pages:
                if pb.page_no == info.page_no:
                    pb.blocks = blocks
                    replaced = True
            if not replaced:
                result.pages.append(PageBlocks(page_no=info.page_no, blocks=blocks))
                result.pages.sort(key=lambda x: x.page_no)
            for i, pt in enumerate(page_texts):
                if pt.page_no == info.page_no:
                    page_texts[i] = new_text
                    break
            else:
                page_texts.append(new_text)
                page_texts.sort(key=lambda x: x.page_no)
    finally:
        result.timings_ms["ocr"] = _ms(t0)


def _mark_ocr_fields(
    fields: list[ExtractedField], ocr_pages: set[int], low_quality: set[int] | None = None
) -> list[ExtractedField]:
    """Fields whose evidence lies on an OCR page get ``method='ocr'`` (rule_id is kept); on a
    page that failed the OCR quality gate they also get the review flag ``ocr_low_quality``."""
    out: list[ExtractedField] = []
    for f in fields:
        ev: Evidence | None = f.evidence
        if ev is not None and ev.page_no in ocr_pages:
            update: dict[str, Any] = {
                "method": "ocr", "evidence": ev.model_copy(update={"source": "ocr"})
            }  # fmt: skip
            if ev.page_no in (low_quality or set()) and "ocr_low_quality" not in f.flags:
                update["flags"] = (*f.flags, "ocr_low_quality")
            f = f.model_copy(update=update)
        out.append(f)
    return out


def run(
    pdf_path: str | Path,
    max_pages: int = DEFAULT_MAX_PAGES,
    *,
    enable_ocr: bool = True,
    ocr_engine: OcrEngine | None = None,
    ocr_langs: Sequence[str] = DEFAULT_OCR_LANGS,
    ocr_dpi: float = DEFAULT_OCR_DPI,
    ocr_deskew: bool = True,
    ocr_binarize: bool = False,
    force_ocr: bool = False,
    should_cancel: cancel.CancelCheck | None = None,
) -> PipelineResult:
    """Run the pipeline. Never raises for document problems; they land in ``errors``.

    OCR (stage ``ocr``) runs only for pages that are probably scanned or have no text layer
    (or all pages with ``force_ocr``). Missing tesseract -> stage error ``ocr_unavailable``,
    everything else is kept.

    ``should_cancel`` (default: the check installed by ``cancel.cancel_scope``) is polled between
    stages and pages; a True result raises ``cancel.PipelineCancelled`` and discards the run."""
    result = PipelineResult(status=PipelineStatus.FAILED)
    should_cancel = should_cancel or cancel.current_cancel_check()
    cancel.raise_if_cancelled(should_cancel)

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
    cancel.raise_if_cancelled(should_cancel)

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
                cancel.raise_if_cancelled(should_cancel)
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

    cancel.raise_if_cancelled(should_cancel)
    if enable_ocr:
        _run_ocr(
            pdf_path, insp, result, page_texts,
            engine=ocr_engine or TesseractCli(), langs=ocr_langs, dpi=ocr_dpi,
            deskew=ocr_deskew, binarize_image=ocr_binarize, force=force_ocr, deadline=deadline,
            should_cancel=should_cancel,
        )  # fmt: skip

    cancel.raise_if_cancelled(should_cancel)
    t0 = time.perf_counter()
    try:
        result.fields = _mark_ocr_fields(
            extract_contract_fields(page_texts),
            set(result.ocr_pages),
            set(result.ocr_low_quality_pages),
        )
    except Exception as exc:
        result.errors.append(StageError(stage="rules", error_type=type(exc).__name__,
                                        message=str(exc)))  # fmt: skip
    result.timings_ms["rules"] = _ms(t0)

    result.status = (
        PipelineStatus.PARTIALLY_COMPLETED if result.errors else PipelineStatus.COMPLETED
    )
    return result
