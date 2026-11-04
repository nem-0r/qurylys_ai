"""Response schema of the assistant (BP-07). No chain-of-thought is ever part of it."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Citation(BaseModel):
    ref: str = Field(description="Marker the answer uses, e.g. S1; assigned by tools")
    kind: Literal["document", "norm"]
    document_id: str | None = None
    page_no: int | None = None
    bbox: list[float] | None = None
    clause_id: str | None = None
    title: str | None = None


class ToolTraceEntry(BaseModel):
    tool: str
    args: dict[str, Any]
    status: Literal["ok", "empty", "error", "unavailable", "rejected"]
    duration_ms: int
    result_summary: str


class Usage(BaseModel):
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: str = "0"


class ChatAnswer(BaseModel):
    conversation_id: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    tool_trace: list[ToolTraceEntry] = Field(default_factory=list)
    model: str
    usage: Usage = Field(default_factory=Usage)
    warnings: list[str] = Field(default_factory=list)
    verified: bool = Field(
        default=True,
        description="False: the model answer contained numbers not found in tool output and "
        "was replaced by a safe fallback (see warnings).",
    )
