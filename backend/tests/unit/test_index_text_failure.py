from pathlib import Path

import pytest

from qurylys.document_processing import pipeline
from qurylys.retrieval.page_text import pdf_page_texts


@pytest.mark.parametrize("stage", ["inspect", "text_extraction", "ocr"])
def test_index_text_rejects_failed_coverage(monkeypatch: pytest.MonkeyPatch, stage: str) -> None:
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.PARTIALLY_COMPLETED,
        pages=[pipeline.PageBlocks(page_no=1, blocks=[])],
        errors=[
            pipeline.StageError(stage=stage, page_no=1, error_type="failed", message="private")
        ],
    )
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_kw: result)
    with pytest.raises(RuntimeError, match="text extraction incomplete") as exc:
        pdf_page_texts(Path("unused.pdf"), ocr=True)
    assert "private" not in str(exc.value)


def test_index_text_keeps_successful_empty_result(monkeypatch: pytest.MonkeyPatch) -> None:
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.COMPLETED,
        pages=[pipeline.PageBlocks(page_no=1, blocks=[])],
    )
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_kw: result)
    assert pdf_page_texts(Path("unused.pdf"), ocr=True) == ()


def test_failed_pipeline_is_not_a_successful_empty_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = pipeline.PipelineResult(status=pipeline.PipelineStatus.FAILED)
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_kw: result)
    with pytest.raises(RuntimeError, match="text extraction incomplete"):
        pdf_page_texts(Path("unused.pdf"), ocr=True)


def test_contract_rule_error_does_not_invalidate_page_text(monkeypatch: pytest.MonkeyPatch) -> None:
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.PARTIALLY_COMPLETED,
        pages=[pipeline.PageBlocks(page_no=1, blocks=[])],
        errors=[pipeline.StageError(stage="rules", error_type="bad_rule", message="x")],
    )
    monkeypatch.setattr(pipeline, "run", lambda *_a, **_kw: result)
    assert pdf_page_texts(Path("unused.pdf"), ocr=False) == ()
