"""Boundary to the document-processing pipeline.

The worker depends only on `PipelineRunner`. The real implementation is
`PymupdfPipelineRunner` (jobs/pymupdf_runner.py); tests inject stubs.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Protocol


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


class PipelineRunner(Protocol):
    def run(self, pdf_path: Path) -> PipelineOutput: ...


class UnconfiguredRunner:
    """Default until the real pipeline is wired in: fails permanently and loudly."""

    def run(self, pdf_path: Path) -> PipelineOutput:
        raise PermanentPipelineError("runner_not_configured", "no PipelineRunner is configured")


_runner: PipelineRunner | None = None


def get_runner() -> PipelineRunner:
    """Injected runner if set, else the one selected by `QURYLYS_PIPELINE_RUNNER`."""
    if _runner is not None:
        return _runner
    from qurylys.core.config import get_settings

    if get_settings().pipeline_runner == "unconfigured":
        return UnconfiguredRunner()
    from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner

    return PymupdfPipelineRunner()


def set_runner(runner: PipelineRunner | None) -> None:
    """Tests inject a stub; `None` restores the configured default."""
    global _runner
    _runner = runner
