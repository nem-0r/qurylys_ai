"""Model-provider contracts shared by product extraction, research runner and agents.

Business code depends on these protocols only — never on a vendor SDK (ADR-004, ADR-007).
Every provider call is recorded in the LLM call ledger (DATA_MODEL: llm_call_ledger) and
hosted calls must pass the budget guard first.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field


class CallPurpose(StrEnum):
    EXTRACTION = "extraction"
    RESEARCH = "research"
    CHAT = "chat"
    EMBEDDING = "embedding"


class FailureKind(StrEnum):
    MODEL = "model"  # model answered, but output unusable (invalid JSON, schema violation)
    INFRA = "infra"  # timeout, connection error, 5xx, rate limit, budget refusal


class ModelConfig(BaseModel):
    """Exact, reproducible model invocation settings (stored with every call)."""

    model_config = ConfigDict(frozen=True)

    provider: str = Field(description="mock | ollama | openai_compatible")
    model_id: str
    model_version: str | None = None
    temperature: float = 0.0
    top_p: float = 1.0
    max_output_tokens: int = 1024
    seed: int | None = None
    timeout_s: float = 120.0
    extra: dict[str, Any] = Field(default_factory=dict)


class StructuredRequest(BaseModel):
    """Ask for JSON matching `json_schema`. Untrusted document text goes only in `user`."""

    system: str
    user: str
    json_schema: dict[str, Any]
    schema_name: str = "extraction"


class LlmResponse(BaseModel):
    raw_text: str
    parsed: dict[str, Any] | None = None  # None when raw_text is not valid JSON
    parse_error: str | None = None
    finish_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int
    cost_usd: Decimal | None = None
    provider_request_id: str | None = None
    provider_model: str | None = None  # model name the provider reports serving (A7 run log)


class LlmCallError(Exception):
    """Raised for infra failures. Model-quality failures are returned in LlmResponse."""

    def __init__(
        self,
        message: str,
        *,
        kind: FailureKind = FailureKind.INFRA,
        possibly_billed: bool = False,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        # True when the request may have reached the provider and been billed (timeout after
        # send, 5xx, unreadable response). BudgetGuard then charges the pessimistic estimate.
        self.possibly_billed = possibly_billed


class OutputModeFallbackRefusedError(LlmCallError):
    """Strict output mode (research): the provider rejected the frozen output mode
    (``json_schema``) and switching to ``json_object`` is forbidden because it would change the
    treatment. This is NOT a model result (never scored as invalid JSON / schema error) and not
    retryable: the research runner aborts the whole run with reason ``REASON``."""

    REASON = "output_mode_fallback_refused"

    def __init__(self, message: str, *, possibly_billed: bool = False) -> None:
        super().__init__(message, kind=FailureKind.INFRA, possibly_billed=possibly_billed)


class BudgetExceededError(LlmCallError):
    def __init__(self, message: str) -> None:
        super().__init__(message, kind=FailureKind.INFRA)


class LedgerEntry(BaseModel):
    """One provider attempt, any purpose. Persisted by a LedgerWriter (DB: llm_call_ledger)."""

    purpose: CallPurpose
    config: ModelConfig
    is_hosted: bool
    project_id: str | None = None
    experiment_run_id: str | None = None
    model_call_id: str | None = None
    attempt_no: int = 1
    outcome: str = Field(description="ok | model_failure | infra_failure | budget_refused")
    failure_kind: FailureKind | None = None
    error: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    latency_ms: int | None = None
    # Per-attempt provider metadata (e.g. effective output mode). The research ledger stores it
    # under ``config["output_mode"]`` of the existing JSONB column: no schema migration.
    output_mode: dict[str, Any] | None = None
    # Provider-reported identity of the response (request id, served model name); stored under
    # ``config["provider_response"]`` of the same JSONB column.
    provider_response: dict[str, Any] | None = None


class LedgerWriter(Protocol):
    def record(self, entry: LedgerEntry) -> None: ...

    def hosted_spend_usd(self) -> Decimal:
        """Cumulative cost of all hosted calls (all purposes) — read by the budget guard."""
        ...


class LlmProvider(Protocol):
    """Text LLM. Implementations: MockLlm, OpenAICompatibleLlm (Ollama + hosted)."""

    @property
    def config(self) -> ModelConfig: ...

    @property
    def is_hosted(self) -> bool: ...

    def complete_structured(self, request: StructuredRequest) -> LlmResponse: ...


@dataclass(frozen=True)
class HeldReservation:
    """A budget reservation a guard left OPEN for its caller to settle atomically with the
    attempt's ledger row (the research runner). `estimate_usd` is the pessimistic charge."""

    id: Any
    estimate_usd: Decimal


class ReservationHolding(Protocol):
    """Optional provider hook (additive): hand over the reservation of the last call made on
    this thread, if the provider was built to retain it. Absent / None = nothing to settle."""

    def take_held_reservation(self) -> HeldReservation | None: ...
