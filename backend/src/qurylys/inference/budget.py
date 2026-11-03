"""BudgetGuard: hard cap on hosted spend, plus a ledger row for every attempt."""

from __future__ import annotations

import threading
from decimal import Decimal

from qurylys.core.config import ModelPrice
from qurylys.inference.base import (
    BudgetExceededError,
    CallPurpose,
    FailureKind,
    LedgerEntry,
    LedgerWriter,
    LlmCallError,
    LlmProvider,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)


class InMemoryLedger:
    def __init__(self) -> None:
        self.entries: list[LedgerEntry] = []
        self._lock = threading.Lock()

    def record(self, entry: LedgerEntry) -> None:
        with self._lock:
            self.entries.append(entry)

    def hosted_spend_usd(self) -> Decimal:
        with self._lock:
            return sum((e.cost_usd or Decimal(0) for e in self.entries if e.is_hosted), Decimal(0))


class BudgetGuard:
    """Wraps a provider. Reservations of in-flight calls count against the cap (D27)."""

    def __init__(
        self,
        inner: LlmProvider,
        ledger: LedgerWriter,
        *,
        hosted_enabled: bool,
        budget_usd: Decimal | float,
        prices: dict[str, ModelPrice] | None = None,
        purpose: CallPurpose = CallPurpose.RESEARCH,
        project_id: str | None = None,
        experiment_run_id: str | None = None,
    ) -> None:
        self._inner = inner
        self._ledger = ledger
        self._enabled = hosted_enabled
        self._budget = Decimal(str(budget_usd))
        self._prices = prices or {}
        self._purpose = purpose
        self._project_id = project_id
        self._run_id = experiment_run_id
        self._lock = threading.Lock()
        self._reserved = Decimal(0)

    @property
    def config(self) -> ModelConfig:
        return self._inner.config

    @property
    def is_hosted(self) -> bool:
        return self._inner.is_hosted

    def estimate_cost_usd(self, request: StructuredRequest) -> Decimal:
        price = self._prices.get(self.config.model_id)
        if price is None:
            raise BudgetExceededError(f"no price for hosted model {self.config.model_id!r}")
        chars = len(request.system) + len(request.user) + len(str(request.json_schema))
        in_tok = Decimal(chars) / 3 + 1  # upper bound: >= 1 token per 3 chars is pessimistic
        out_tok = Decimal(self.config.max_output_tokens)
        return (in_tok * price.input_per_1m + out_tok * price.output_per_1m) / Decimal(1_000_000)

    def _entry(self, outcome: str, attempt_no: int, **kw: object) -> LedgerEntry:
        return LedgerEntry(
            purpose=self._purpose,
            config=self.config,
            is_hosted=self.is_hosted,
            project_id=self._project_id,
            experiment_run_id=self._run_id,
            attempt_no=attempt_no,
            outcome=outcome,
            **kw,
        )

    def complete_structured(
        self, request: StructuredRequest, *, attempt_no: int = 1
    ) -> LlmResponse:
        reserved = Decimal(0)
        if self.is_hosted:
            try:
                if not self._enabled:
                    raise BudgetExceededError("hosted LLM calls are disabled (opt-in)")
                estimate = self.estimate_cost_usd(request)
                with self._lock:
                    spent = self._ledger.hosted_spend_usd()
                    if spent + self._reserved + estimate > self._budget:
                        raise BudgetExceededError(
                            f"hosted budget exceeded: spent {spent} + reserved {self._reserved} "
                            f"+ estimate {estimate} > cap {self._budget} USD"
                        )
                    self._reserved += estimate
                    reserved = estimate
            except BudgetExceededError as e:
                self._ledger.record(
                    self._entry(
                        "budget_refused", attempt_no, failure_kind=FailureKind.INFRA, error=str(e)
                    )
                )
                raise
        try:
            try:
                resp = self._inner.complete_structured(request)
            except LlmCallError as e:
                # Failed call: charge nothing known. Record before releasing the reservation.
                outcome = (
                    "budget_refused"
                    if isinstance(e, BudgetExceededError)
                    else "infra_failure"
                    if e.kind is FailureKind.INFRA
                    else "model_failure"
                )
                self._ledger.record(
                    self._entry(outcome, attempt_no, failure_kind=e.kind, error=str(e))
                )
                raise
            cost = resp.cost_usd
            if self.is_hosted and cost is None:
                cost = reserved  # usage unknown: charge the pessimistic estimate
            self._ledger.record(
                self._entry(
                    "model_failure" if resp.parse_error else "ok",
                    attempt_no,
                    failure_kind=FailureKind.MODEL if resp.parse_error else None,
                    error=resp.parse_error,
                    input_tokens=resp.input_tokens,
                    output_tokens=resp.output_tokens,
                    cost_usd=cost,
                    latency_ms=resp.latency_ms,
                )
            )
            return resp
        finally:
            if reserved:
                with self._lock:
                    self._reserved -= reserved
