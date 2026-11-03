"""Adapter: `document_processing.pipeline.run` (PipelineResult) -> worker DTOs (PipelineOutput)."""

import json
import time
from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from qurylys.document_processing import pipeline
from qurylys.document_processing.tables import extract_tables
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.rules.boq import BoqLineRecord, build_boq_lines
from qurylys.jobs.runner import (
    EvidenceOutput,
    FieldOutput,
    PageOutput,
    PermanentPipelineError,
    PipelineOutput,
)

PIPELINE_VERSION = "pymupdf-rules-1"

# pipeline stage name -> job_stage enum value (db.models.STAGE_NAMES). Explicit on purpose:
# an unmapped stage means the pipeline changed and this adapter was not updated.
STAGE_MAP: dict[str, str] = {
    "inspect": "inspect",
    "text_extraction": "text",
    "ocr": "ocr",
    "rules": "extract",
}

# error_type of a failed inspection -> job error category
_FATAL_CATEGORY: dict[str, str] = {
    "PdfCorruptError": "corrupt_pdf",
    "PdfEncryptedError": "encrypted_pdf",
    "PdfEmptyError": "empty_pdf",
}


class UnknownStageError(Exception):
    """The pipeline reported a stage this adapter does not map to the job_stage enum."""


def map_stage(stage: str) -> str:
    try:
        return STAGE_MAP[stage]
    except KeyError:
        raise UnknownStageError(f"unmapped pipeline stage {stage!r}") from None


def _decimal(value: str | dict[str, Any] | None) -> Decimal | None:
    if not isinstance(value, str):
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _date(value: str | dict[str, Any] | None) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _normalized_text(value: str | dict[str, Any] | None) -> str | None:
    """Structured values (party, deadline) are stored as canonical JSON text."""
    if value is None or isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _adapt_field(f: ExtractedField) -> FieldOutput:
    if f.status is FieldStatus.NOT_FOUND:
        return FieldOutput(field_name=f.field_name, value_type=f.value_type, found=False)
    evidence: tuple[EvidenceOutput, ...] = ()
    if f.evidence is not None:
        e = f.evidence
        evidence = (
            EvidenceOutput(
                page_no=e.page_no,
                bbox=tuple(Decimal(repr(x)) for x in e.bbox),  # type: ignore[arg-type]
                text_span=e.text_span,
                char_start=e.char_start,
                char_end=e.char_end,
                source=e.source,
            ),
        )
    return FieldOutput(
        field_name=f.field_name,
        value_type=f.value_type,
        method=f.method,
        raw_value=f.raw_value,
        normalized_value=_normalized_text(f.normalized_value),
        normalized_decimal=_decimal(f.normalized_value) if f.value_type == "decimal" else None,
        normalized_date=_date(f.normalized_value) if f.value_type == "date" else None,
        rule_id=f.rule_id,
        evidence=evidence,
    )


def adapt(result: pipeline.PipelineResult) -> PipelineOutput:
    """Pure conversion. Raises PermanentPipelineError for a failed run, UnknownStageError."""
    stage_errors: dict[str, list[str]] = {}
    for err in result.errors:
        where = f"page {err.page_no}: " if err.page_no is not None else ""
        stage_errors.setdefault(map_stage(err.stage), []).append(
            f"{where}{err.error_type}: {err.message}"
        )
    timings = {map_stage(k): round(v) for k, v in result.timings_ms.items()}

    if result.status is pipeline.PipelineStatus.FAILED or result.inspection is None:
        first = result.errors[0] if result.errors else None
        category = _FATAL_CATEGORY.get(first.error_type if first else "", "pipeline_failed")
        raise PermanentPipelineError(
            category, first.message if first else "pipeline failed without an error"
        )

    pages = tuple(
        PageOutput(
            page_no=p.page_no,
            width=Decimal(repr(p.width)),
            height=Decimal(repr(p.height)),
            rotation=p.rotation,
            has_text_layer=p.has_text_layer,
            text_char_count=p.char_count,
            is_probably_scanned=p.probable_scanned,
        )
        for p in result.inspection.pages
    )
    return PipelineOutput(
        pages=pages,
        fields=tuple(_adapt_field(f) for f in result.fields),
        pipeline_version=PIPELINE_VERSION,
        methods=("rule", "ocr") if result.ocr_pages else ("rule",),
        stage_timings=timings,
        stage_errors={stage: "; ".join(msgs) for stage, msgs in stage_errors.items()},
        # Real document page count, even when inspection was truncated by max_pages (sec #20).
        page_count=result.inspection.page_count if result.inspection else None,
    )


def extract_boq(pdf_path: Path, output: PipelineOutput) -> PipelineOutput:
    """Add BoQ lines (stage ``tables``) to ``output``. Never raises: a failure is recorded as a
    stage error (job becomes PARTIALLY_COMPLETED) and everything else is kept."""
    t0 = time.perf_counter()
    errors = dict(output.stage_errors)
    lines: tuple[BoqLineRecord, ...] = ()
    try:
        found = extract_tables(pdf_path)
        lines = tuple(build_boq_lines(found.tables))
        if found.errors:
            errors["tables"] = "; ".join(found.errors)
    except Exception as exc:  # isolation: reported, not swallowed
        errors["tables"] = f"{type(exc).__name__}: {exc}"
    timings = dict(output.stage_timings)
    if lines or "tables" in errors:  # a document without any table records no tables stage
        timings["tables"] = round((time.perf_counter() - t0) * 1000)
    return replace(output, boq_lines=lines, stage_timings=timings, stage_errors=errors)


class PymupdfPipelineRunner:
    def run(self, pdf_path: Path) -> PipelineOutput:
        return extract_boq(pdf_path, adapt(pipeline.run(pdf_path)))
