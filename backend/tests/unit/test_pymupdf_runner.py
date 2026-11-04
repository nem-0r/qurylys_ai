"""Adapter PipelineResult -> PipelineOutput (pure; no database)."""

from decimal import Decimal

import pytest

from qurylys.db.models import STAGE_NAMES
from qurylys.document_processing import pdf, pipeline
from qurylys.extraction.models import Evidence, ExtractedField, FieldStatus
from qurylys.jobs.pymupdf_runner import STAGE_MAP, UnknownStageError, adapt, map_stage
from qurylys.jobs.runner import PermanentPipelineError


def _inspection() -> pdf.PdfInspection:
    return pdf.PdfInspection(
        page_count=1,
        pages=[
            pdf.PageInfo(
                page_no=1,
                width=842.0,
                height=595.0,
                rotation=90,
                has_text_layer=True,
                char_count=120,
                probable_scanned=False,
            )
        ],
    )


def test_every_mapped_stage_is_a_job_stage_enum_value() -> None:
    assert set(STAGE_MAP.values()) <= set(STAGE_NAMES)


def test_unknown_stage_raises() -> None:
    with pytest.raises(UnknownStageError):
        map_stage("ocr_magic")
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.COMPLETED,
        inspection=_inspection(),
        timings_ms={"inspect": 1.0, "brand_new_stage": 2.0},
    )
    with pytest.raises(UnknownStageError):
        adapt(result)
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.PARTIALLY_COMPLETED,
        inspection=_inspection(),
        errors=[pipeline.StageError(stage="mystery", error_type="X", message="m")],
    )
    with pytest.raises(UnknownStageError):
        adapt(result)


def test_adapts_pages_fields_not_found_and_stage_errors() -> None:
    found = ExtractedField(
        field_name="completion_deadline",
        value_type="deadline",
        status=FieldStatus.FOUND,
        raw_value="90 дней",
        normalized_value={"kind": "duration", "amount": 90, "unit": "calendar_day"},
        rule_id="r1",
        evidence=Evidence(
            page_no=1,
            bbox=(1.5, 2.0, 30.25, 4.0),
            page_width=842.0,
            page_height=595.0,
            text_span="90 дней",
            char_start=3,
            char_end=10,
        ),
    )
    amount = ExtractedField(
        field_name="total_amount",
        value_type="decimal",
        status=FieldStatus.FOUND,
        raw_value="1 250 000,00",
        normalized_value="1250000.00",
    )
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.PARTIALLY_COMPLETED,
        inspection=_inspection(),
        fields=[found, amount, ExtractedField.not_found("contract_number", "string")],
        timings_ms={"inspect": 1.4, "text_extraction": 2.6, "rules": 0.2},
        errors=[
            pipeline.StageError(
                stage="text_extraction", page_no=2, error_type="Boom", message="bad page"
            )
        ],
    )
    out = adapt(result)
    page = out.pages[0]
    assert (page.width, page.height, page.rotation, page.has_text_layer) == (
        Decimal("842.0"),
        Decimal("595.0"),
        90,
        True,
    )
    assert out.stage_timings == {"inspect": 1, "text": 3, "extract": 0}
    assert out.stage_errors == {"text": "page 2: Boom: bad page"}
    deadline, total, missing = out.fields
    assert deadline.normalized_value == '{"amount": 90, "kind": "duration", "unit": "calendar_day"}'
    assert deadline.evidence[0].bbox == (
        Decimal("1.5"),
        Decimal("2.0"),
        Decimal("30.25"),
        Decimal("4.0"),
    )
    assert deadline.evidence[0].text_span == "90 дней"
    assert deadline.rule_id == "r1"
    assert total.normalized_decimal == Decimal("1250000.00")
    assert missing.found is False
    assert missing.raw_value is None and missing.normalized_value is None
    assert missing.evidence == ()


@pytest.mark.parametrize(
    ("error_type", "category"),
    [
        ("PdfCorruptError", "corrupt_pdf"),
        ("PdfEncryptedError", "encrypted_pdf"),
        ("PdfEmptyError", "empty_pdf"),
        ("Whatever", "pipeline_failed"),
    ],
)
def test_failed_pipeline_is_a_permanent_error(error_type: str, category: str) -> None:
    result = pipeline.PipelineResult(
        status=pipeline.PipelineStatus.FAILED,
        errors=[pipeline.StageError(stage="inspect", error_type=error_type, message="nope")],
        timings_ms={"inspect": 1.0},
    )
    with pytest.raises(PermanentPipelineError) as exc:
        adapt(result)
    assert exc.value.category == category


@pytest.mark.parametrize(
    ("pdf_name", "expected"),
    [
        ("contract_ru.pdf", "ru"),
        ("contract_kk.pdf", "kk"),
        ("contract_mixed.pdf", {"mixed", "kk"}),
    ],
)
def test_runner_sets_document_language_not_unknown(pdf_name: str, expected: str | set[str]) -> None:
    """QA regression: documents.language stayed 'unknown' for every upload (runner never set it)."""
    from pathlib import Path

    from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner

    path = Path(__file__).resolve().parents[3] / "datasets" / "synthetic" / pdf_name
    language = PymupdfPipelineRunner().run(path).language
    assert language in (expected if isinstance(expected, set) else {expected})
