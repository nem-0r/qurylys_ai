"""Extraction output contracts (names follow docs/DATA_MODEL.md extracted_field/field_evidence)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class FieldStatus(StrEnum):
    FOUND = "found"
    NOT_FOUND = "not_found"


class Evidence(BaseModel):
    """Where a value came from. bbox: [x0, y0, x1, y1] points, displayed top-left origin."""

    model_config = ConfigDict(frozen=True)

    page_no: int = Field(ge=1)
    bbox: tuple[float, float, float, float]
    page_width: float
    page_height: float
    text_span: str
    char_start: int = Field(ge=0, description="Offset in the page text built by PageText")
    char_end: int = Field(ge=0)
    source: Literal["text_layer", "ocr"] = "text_layer"


class ExtractedField(BaseModel):
    model_config = ConfigDict(frozen=True)

    field_name: str
    value_type: Literal["string", "date", "decimal", "party", "currency", "deadline"]
    status: FieldStatus
    raw_value: str | None = None
    # Strings, ISO dates, Decimal-as-string, or small JSON objects (party, deadline).
    normalized_value: str | dict[str, Any] | None = None
    # Also represents persisted predictions when preparing a post-LLM fallback.
    # The method never grants missingness or permission to replace a found value.
    method: Literal["rule", "ocr", "llm", "vlm"] = "rule"
    rule_id: str | None = None
    evidence: Evidence | None = None
    reason: str | None = Field(
        default=None, description="Why a not_found field was rejected (e.g. negative_amount)"
    )
    flags: tuple[str, ...] = Field(
        default=(), description="Review flags, e.g. 'homoglyph_suspected' (value is NOT rewritten)"
    )
    normalized_candidate: str | None = Field(
        default=None,
        description="Suggested alternative value for a flagged field; never replaces the raw value",
    )

    @classmethod
    def not_found(
        cls, field_name: str, value_type: str, reason: str | None = None
    ) -> ExtractedField:
        return cls(
            field_name=field_name,
            value_type=value_type,
            status=FieldStatus.NOT_FOUND,
            reason=reason,
        )
