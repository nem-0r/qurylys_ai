"""Boundary to the document-processing pipeline.

The worker depends only on `PipelineRunner`. The real implementation is
`PymupdfPipelineRunner` (jobs/pymupdf_runner.py); tests inject stubs.
"""

import inspect
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from qurylys.extraction.rules.boq import BoqLineRecord


class PipelineError(Exception):
    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category
        self.message = message


class PermanentPipelineError(PipelineError):
    """Deterministic failure (corrupt/encrypted PDF): retrying cannot help."""


class TransientPipelineError(PipelineError):
    """Environmental failure (timeout, provider 5xx): job goes RETRYING -> QUEUED."""


@dataclass(frozen=True)
class PageOutput:
    page_no: int
    width: Decimal
    height: Decimal
    rotation: int
    has_text_layer: bool
    text_char_count: int = 0
    is_probably_scanned: bool = False


@dataclass(frozen=True)
class EvidenceOutput:
    page_no: int
    bbox: tuple[Decimal, Decimal, Decimal, Decimal]
    text_span: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    source: str = "text_layer"


@dataclass(frozen=True)
class FieldOutput:
    field_name: str
    value_type: str
    method: str = "rule"
    raw_value: str | None = None
    normalized_value: str | None = None
    normalized_decimal: Decimal | None = None
    normalized_date: date | None = None
    rule_id: str | None = None
    uncalibrated_confidence: Decimal | None = None
    evidence: tuple[EvidenceOutput, ...] = ()
    # Review flags (ocr_low_quality, amount_words_mismatch, needs_review, match:*, ...).
    flags: tuple[str, ...] = ()
    # False: the rule ran but found nothing. Stored as a row with no value, never a guess.
    found: bool = True


@dataclass(frozen=True)
class PipelineOutput:
    pages: tuple[PageOutput, ...]
    fields: tuple[FieldOutput, ...]
    pipeline_version: str
    methods: tuple[str, ...] = ("rule",)
    doc_type: str = "unknown"
    language: str = "unknown"
    stage_timings: dict[str, int] = field(default_factory=dict)
    # stage -> message. Non-empty means PARTIALLY_COMPLETED (results are still kept).
    stage_errors: dict[str, str] = field(default_factory=dict)
    # stage -> informational note (never an error; does not downgrade the job status).
    stage_notes: dict[str, str] = field(default_factory=dict)
    # Real page count of the PDF (may exceed len(pages) when processing was truncated).
    page_count: int | None = None
    # BoQ table rows (docs/DATA_MODEL.md boq_line); empty for documents without a BoQ table.
    boq_lines: tuple[BoqLineRecord, ...] = ()
    # LLM fallback audit record (provider, model, params, prompt version, bounded raw response);
    # persisted as extraction_run.provider/model_id/.../raw_output. None when no call was made.
    llm_audit: dict[str, Any] | None = None
    # Pages NOT read for tables (see document_processing.tables.coverage); None = not known.
    tables_coverage: dict[str, Any] | None = None


class PipelineRunner(Protocol):
    def run(self, pdf_path: Path, methods: Sequence[str] | None = None) -> PipelineOutput: ...


def run_with_methods(
    runner: PipelineRunner, pdf_path: Path, methods: Sequence[str]
) -> PipelineOutput:
    """Call `runner.run`, passing `methods` when the runner accepts it.

    Stub runners written before the `methods` kwarg existed (`run(self, pdf_path)`) keep working.
    """
    params = inspect.signature(runner.run).parameters
    if "methods" in params or any(p.kind is p.VAR_KEYWORD for p in params.values()):
        return runner.run(pdf_path, methods=methods)
    return runner.run(pdf_path)


class UnconfiguredRunner:
    """Default until the real pipeline is wired in: fails permanently and loudly."""

    def run(self, pdf_path: Path, methods: Sequence[str] | None = None) -> PipelineOutput:
        raise PermanentPipelineError("runner_not_configured", "no PipelineRunner is configured")


_runner: PipelineRunner | None = None


def get_runner() -> PipelineRunner:
    """Injected runner if set, else the one selected by `QURYLYS_PIPELINE_RUNNER`."""
    if _runner is not None:
        return _runner
    from qurylys.core.config import get_settings

    settings = get_settings()
    if settings.pipeline_runner == "unconfigured":
        return UnconfiguredRunner()
    if settings.pipeline_isolation:  # untrusted PDFs are parsed in a limited child process
        from qurylys.jobs.isolation import SubprocessPipelineRunner

        return SubprocessPipelineRunner(settings)
    from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner

    return PymupdfPipelineRunner()


def set_runner(runner: PipelineRunner | None) -> None:
    """Tests inject a stub; `None` restores the configured default."""
    global _runner
    _runner = runner
