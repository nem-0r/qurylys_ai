"""Regression: a document above the pipeline page cap used to fail indexing with a bare
RuntimeError (the limit error was treated as extraction failure). Synthetic inputs only."""

from pathlib import Path

import pytest

from qurylys.document_processing import pipeline
from qurylys.document_processing.pdf import PdfInspection
from qurylys.jobs.isolation import ChildException, IsolationError, _unwrap
from qurylys.retrieval.indexing import safe_error_code
from qurylys.retrieval.page_text import (
    PageTextResult,
    TextExtractionIncomplete,
    pdf_page_texts_covered,
)


def _result(n_processed: int, total: int, errors: list[pipeline.StageError]) -> object:
    insp = PdfInspection.model_construct(page_count=total)
    return pipeline.PipelineResult(
        status=pipeline.PipelineStatus.PARTIALLY_COMPLETED,
        inspection=insp,
        pages=[
            pipeline.PageBlocks(page_no=i, blocks=[_block(f"page {i} text")])
            for i in range(1, n_processed + 1)
        ],
        errors=errors,
    )


def _block(text: str) -> object:
    from qurylys.document_processing.pdf import TextBlock

    return TextBlock.model_construct(text=text)


def test_page_limit_is_partial_not_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    err = pipeline.StageError(
        stage="inspect", error_type="PageLimitExceeded", message="1270 pages; only first 500"
    )
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_k: _result(500, 1270, [err]))
    out = pdf_page_texts_covered(Path("unused.pdf"), ocr=False)
    assert len(out.pages) == 500
    assert out.partial_reason == "limit_exceeded:pages"
    assert out.coverage_note() == "partial:limit_exceeded:pages:500/1270"


def test_unknown_inspect_error_still_fails_with_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    err = pipeline.StageError(stage="text_extraction", error_type="boom", message="private")
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_k: _result(3, 3, [err]))
    with pytest.raises(TextExtractionIncomplete) as exc:
        pdf_page_texts_covered(Path("unused.pdf"), ocr=False)
    assert exc.value.reason == "text_incomplete:text_extraction"
    assert "private" not in str(exc.value)


def test_low_quality_ocr_page_is_indexed_not_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The OCR quality gate is a reliability note (field flags carry it to review): the page text
    exists, so the document is indexed as complete instead of being dropped from search."""
    low = pipeline.StageError(
        stage="ocr", page_no=2, error_type="ocr_low_quality", message="score 0.21 < gate"
    )
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_k: _result(3, 3, [low]))
    out = pdf_page_texts_covered(Path("unused.pdf"), ocr=True)
    assert [n for n, _ in out.pages] == [1, 2, 3]
    assert out.partial_reason is None and out.coverage_note() is None


def test_real_ocr_error_next_to_low_quality_still_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    errs = [
        pipeline.StageError(stage="ocr", page_no=1, error_type="ocr_low_quality", message="q"),
        pipeline.StageError(stage="ocr", page_no=2, error_type="TesseractError", message="x"),
    ]
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_k: _result(3, 3, errs))
    with pytest.raises(TextExtractionIncomplete) as exc:
        pdf_page_texts_covered(Path("unused.pdf"), ocr=True)
    assert exc.value.reason == "text_incomplete:ocr"


def test_single_page_ocr_timeout_is_partial(monkeypatch: pytest.MonkeyPatch) -> None:
    errs = [
        pipeline.StageError(stage="ocr", page_no=7, error_type="ocr_timeout", message="t"),
        pipeline.StageError(stage="ocr", page_no=9, error_type="ocr_low_quality", message="q"),
    ]
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_k: _result(9, 9, errs))
    out = pdf_page_texts_covered(Path("unused.pdf"), ocr=True)
    assert len(out.pages) == 9
    assert out.coverage_note() == "partial:page_skipped:ocr_timeout:9/9"


@pytest.mark.parametrize("kind", ["ocr_unavailable", "ocr_failed"])
def test_engine_level_ocr_errors_still_fail(monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    err = pipeline.StageError(stage="ocr", page_no=1, error_type=kind, message="x")
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_k: _result(3, 3, [err]))
    with pytest.raises(TextExtractionIncomplete):
        pdf_page_texts_covered(Path("unused.pdf"), ocr=True)


def test_wire_roundtrip_drops_unsafe_reason() -> None:
    r = PageTextResult(((1, "a"),), "limit_exceeded:pages", 1, 9)
    assert PageTextResult.from_wire(r.to_wire()) == r
    bad = {**r.to_wire(), "partial_reason": "secret text here"}
    assert PageTextResult.from_wire(bad).partial_reason is None


def test_child_exception_keeps_class_and_reason_only() -> None:
    payload = {"err": {"kind": "exception", "type": "TextExtractionIncomplete",
                       "reason": "text_incomplete:inspect"}}  # fmt: skip
    with pytest.raises(ChildException) as exc:
        _unwrap(payload)
    assert str(exc.value) == "child_exception:TextExtractionIncomplete:text_incomplete:inspect"
    assert isinstance(exc.value, RuntimeError)
    assert (
        safe_error_code(exc.value)
        == "ChildException:TextExtractionIncomplete:text_incomplete:inspect"
    )


def test_safe_error_code_variants() -> None:
    assert safe_error_code(IsolationError("memory", "x private")) == "IsolationError:memory"
    assert safe_error_code(ValueError("private text")) == "ValueError"
    assert safe_error_code(ChildException("bad type!!", "Bad Reason")) == "ChildException:unknown"
