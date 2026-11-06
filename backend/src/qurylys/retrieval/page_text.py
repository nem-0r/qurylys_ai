"""Per-page plain text of a PDF for indexing (no DB, no embedding model).

Source choice (documented decision): page texts are NOT persisted by the processing pipeline, so
the index task re-extracts them. Text-layer pages cost milliseconds (PyMuPDF). OCR is re-run
only when the document has pages the pipeline flagged as scanned (``ocr=True``); it is the same
engine and settings as the processing run, so the text matches what the user saw. This runs in
the isolated child (``jobs.isolation`` target ``page_texts``), never in the embedding worker.
"""

from __future__ import annotations

from pathlib import Path

from qurylys.document_processing import pipeline


def pdf_page_texts(path: str | Path, *, ocr: bool) -> tuple[tuple[int, str], ...]:
    result = pipeline.run(path, enable_ocr=ocr)
    # The processing pipeline preserves partial pages instead of raising. Publishing
    # those pages as a complete generation would garbage-collect valid old chunks.
    # Contract-field rule errors do not invalidate page text; coverage errors do.
    if result.status == pipeline.PipelineStatus.FAILED or any(
        error.stage in {"inspect", "text_extraction", "ocr"} for error in result.errors
    ):
        raise RuntimeError("Document text extraction incomplete")
    out: list[tuple[int, str]] = []
    for page in result.pages:  # OCR pages have their blocks replaced by OCR blocks
        text = "\n".join(b.text for b in page.blocks).strip()
        if text:
            out.append((page.page_no, text))
    return tuple(out)
