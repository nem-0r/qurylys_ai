"""Adapter: `document_processing.pipeline.run` (PipelineResult) -> worker DTOs (PipelineOutput)."""

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from qurylys.core.table_coverage import build_coverage
from qurylys.document_processing import pipeline
from qurylys.document_processing.ocr.boxes import OcrWordBox
from qurylys.document_processing.tables import extract_tables
from qurylys.document_processing.tables.extract import Word
from qurylys.document_processing.tables.vocab import header_role, is_header_roles
from qurylys.extraction.llm.prompt import PROMPT_VERSION as LLM_PROMPT_VERSION
from qurylys.extraction.llm.resolve import ProviderFactory, default_provider_factory
from qurylys.extraction.llm.stage import STAGE as LLM_STAGE
from qurylys.extraction.llm.stage import LlmField, run_llm_stage
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.rules.boq import BoqLineRecord, build_boq_lines, numeric_range_note
from qurylys.extraction.rules.boq_ocr import mark_ocr_lines
from qurylys.extraction.rules.text import PageText
from qurylys.jobs.runner import (
    EvidenceOutput,
    FieldOutput,
    PageOutput,
    PermanentPipelineError,
    PipelineOutput,
)
from qurylys.retrieval.chunking import detect_language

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
        flags=tuple(f.flags),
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


def _looks_like_boq_header(text: str) -> bool:
    """A BoQ header: >= 3 distinct column roles inside two consecutive OCR lines, or a page-wide
    spread of >= 4 roles (garbled/wrapped header). Roles pooled over a whole contract page reach
    3 on ordinary prose words (measured: 62/115 contract scans), so a plain page-wide check
    raised a false "BoQ incomplete" error for contracts."""
    lines = text.splitlines() or [text]
    for i in range(len(lines)):
        tokens = " ".join(lines[i : i + 2]).split()
        if is_header_roles({r for token in tokens if (r := header_role(token))}):
            return True
    roles = {r for token in text.split() if (r := header_role(token))}
    return len(roles) >= 4 and is_header_roles(roles)


def extract_boq(
    pdf_path: Path,
    output: PipelineOutput,
    *,
    ocr_text: Mapping[int, str] | None = None,
    ocr_boxes: Mapping[int, Sequence[OcrWordBox]] | None = None,
) -> PipelineOutput:
    """Add BoQ lines (stage ``tables``) to ``output``. Never raises: a failure is recorded as a
    stage error (job becomes PARTIALLY_COMPLETED) and everything else is kept.

    Tables come from the text layer; a scanned page is read from its OCR word boxes
    (``ocr_boxes``: page -> boxes) through the borderless path, bounded by
    ``QURYLYS_OCR_TABLE_MAX_PAGES`` and a per-page time budget. Those lines carry
    ``method="ocr"``, ``source:ocr`` and, for weak numeric cells, ``ocr_low_confidence``.
    A scanned page that stays unread and whose OCR text carries a BoQ header (``ocr_text``:
    page -> OCR text), or any scanned page when other lines exist, is recorded as a ``tables``
    stage error, so a partial BoQ is never presented as a complete one."""
    t0 = time.perf_counter()
    errors = dict(output.stage_errors)
    lines: tuple[BoqLineRecord, ...] = ()
    coverage: dict[str, Any] | None = None
    try:
        boxes = {n: list(b) for n, b in (ocr_boxes or {}).items() if b}
        found = extract_tables(
            pdf_path, ocr_words={n: [Word(w.text, w.bbox) for w in b] for n, b in boxes.items()}
        )
        lines = tuple(
            mark_ocr_lines(
                build_boq_lines(found.tables),
                {n: boxes[n] for n in found.ocr_pages_read},
            )
        )
        notes = list(found.errors)
        if (range_note := numeric_range_note(lines)) is not None:
            notes.append(range_note)
        scanned = [
            p.page_no
            for p in output.pages
            if p.is_probably_scanned and p.page_no not in found.ocr_pages_read
        ]
        if scanned and (
            lines
            or any(_looks_like_boq_header(t) for n, t in (ocr_text or {}).items() if n in scanned)
        ):
            notes.append(
                f"unsupported: scanned page(s) {scanned} not read for tables (OCR table "
                "geometry is not supported); the BoQ is incomplete"
            )
        if notes:
            errors["tables"] = "; ".join(notes)
            unread = set(found.unread_pages)
            if scanned and any(n.startswith("unsupported: scanned") for n in notes):
                unread.update(scanned)
            coverage = build_coverage(unread)
    except Exception as exc:  # isolation: reported, not swallowed
        errors["tables"] = f"{type(exc).__name__}: {exc}"
    timings = dict(output.stage_timings)
    if lines or "tables" in errors:  # a document without any table records no tables stage
        timings["tables"] = round((time.perf_counter() - t0) * 1000)
    return replace(
        output,
        boq_lines=lines,
        stage_timings=timings,
        stage_errors=errors,
        tables_coverage=coverage,
    )


def _page_texts(result: pipeline.PipelineResult) -> list[PageText]:
    dims = {p.page_no: p for p in (result.inspection.pages if result.inspection else [])}
    return [
        PageText.from_blocks(pb.page_no, dims[pb.page_no].width, dims[pb.page_no].height, pb.blocks)
        for pb in result.pages
        if pb.page_no in dims
    ]


def _llm_field_output(f: LlmField, ocr_pages: Sequence[int]) -> FieldOutput:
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
                source="ocr" if e.page_no in ocr_pages else "text_layer",
            ),
        )
    value_type = f.value_type
    return FieldOutput(
        field_name=f.field_name,
        value_type=value_type,
        method="llm",
        raw_value=f.raw_value,
        normalized_value=_normalized_text(f.normalized_value),
        normalized_decimal=_decimal(f.normalized_value) if value_type == "decimal" else None,
        normalized_date=_date(f.normalized_value) if value_type == "date" else None,
        rule_id=f.rule_id,
        evidence=evidence,  # empty -> persisted as evidence_status "unlocated"
    )


def apply_llm_stage(
    result: pipeline.PipelineResult,
    output: PipelineOutput,
    pdf_path: Path,
    factory: ProviderFactory,
    *,
    max_chars: int = 30000,
) -> PipelineOutput:
    """Fill ONLY fields still not found after rules/OCR. Found fields are never touched.
    Never raises: problems become stage error ``llm`` (job PARTIALLY_COMPLETED)."""
    missing = [(f.field_name, f.value_type) for f in output.fields if not f.found]
    if not missing:
        return output
    t0 = time.perf_counter()
    errors = dict(output.stage_errors)
    try:
        provider, why = factory(pdf_path)
        if provider is None:
            errors[LLM_STAGE] = why or "provider_unavailable"
            return replace(output, stage_errors=errors)
        res = run_llm_stage(missing, _page_texts(result), provider, max_chars=max_chars)
    except Exception as exc:  # isolation: reported, rule results kept
        errors[LLM_STAGE] = f"{type(exc).__name__}: {exc}"
        return replace(output, stage_errors=errors)
    notes: list[str] = []
    if res.error:
        notes.append(res.error)
    if res.rejected:
        notes.append("rejected_values: " + ", ".join(f"{k}={v}" for k, v in res.rejected.items()))
    if notes:
        errors[LLM_STAGE] = "; ".join(notes)
    new = {f.field_name: _llm_field_output(f, result.ocr_pages) for f in res.fields}
    fields = tuple(new.get(f.field_name, f) if not f.found else f for f in output.fields)
    timings = dict(output.stage_timings)
    timings[LLM_STAGE] = round((time.perf_counter() - t0) * 1000)
    cfg = res.model_config_
    version = output.pipeline_version
    methods = output.methods
    if res.called and cfg is not None:
        version = f"{version}+{LLM_PROMPT_VERSION}:{cfg.provider}/{cfg.model_id}"
        methods = (*methods, "llm")
    audit: dict[str, Any] | None = None
    if res.called and cfg is not None:
        audit = {
            "provider": cfg.provider,
            "model_id": cfg.model_id,
            "model_version": cfg.model_version,
            "prompt_version": res.prompt_version,
            "params": cfg.model_dump(mode="json"),
            "raw_output": {
                "raw_text": res.raw_text,
                "finish_reason": res.finish_reason,
                "truncated_input": res.truncated,
                "error": res.error,
                "rejected": dict(res.rejected),
            },
        }
    return replace(
        output,
        fields=fields,
        stage_errors=errors,
        stage_timings=timings,
        pipeline_version=version,
        methods=methods,
        llm_audit=audit,
    )


def detect_document_language(pages: Sequence[PageText]) -> str:
    """ru | kk | mixed | unknown from page text (documents.language; never left at the default).

    Pages are classified one by one; both ru and kk pages -> ``mixed``. A single page (or a
    document whose pages agree) takes the whole-text verdict, so Kazakh-only letters in a mostly
    Russian page still yield ``kk`` per ``detect_language``'s threshold."""
    per_page = {detect_language(p.text) for p in pages} - {"und"}
    if per_page == {"ru", "kk"}:
        return "mixed" if len(pages) > 1 else "kk"
    if len(per_page) == 1:
        return per_page.pop()
    whole = detect_language("\n".join(p.text for p in pages))
    return "unknown" if whole == "und" else whole


class PymupdfPipelineRunner:
    def __init__(
        self,
        *,
        llm_provider_factory: ProviderFactory | None = None,
        llm_max_chars: int | None = None,
    ) -> None:
        self._llm_factory = llm_provider_factory
        self._llm_max_chars = llm_max_chars

    def run(self, pdf_path: Path, methods: Sequence[str] | None = None) -> PipelineOutput:
        result = pipeline.run(pdf_path)
        texts = _page_texts(result)
        ocr_text = {t.page_no: t.text for t in texts if t.page_no in result.ocr_pages}
        output = extract_boq(
            pdf_path, adapt(result), ocr_text=ocr_text, ocr_boxes=result.ocr_word_boxes
        )
        output = replace(output, language=detect_document_language(texts))
        if "llm" not in (methods or ("rule",)):
            return output
        from qurylys.core.config import get_settings

        settings = get_settings()
        return apply_llm_stage(
            result,
            output,
            pdf_path,
            self._llm_factory or default_provider_factory(settings),
            max_chars=self._llm_max_chars or settings.extraction_llm_max_chars,
        )
