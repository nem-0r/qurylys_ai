"""BudgetGuard: hard cap on hosted spend, plus a ledger row for every attempt."""

from __future__ import annotations

import threading
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable

from qurylys.core.config import ModelPrice
from qurylys.inference.base import (
    BudgetExceededError,
    CallPurpose,
    FailureKind,
    HeldReservation,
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


@runtime_checkable
class ReservingLedger(Protocol):
    """A ledger that can hold budget reservations durably and across processes
    (DbLedgerWriter: llm_budget_reservation + advisory lock)."""

    def reserve(
        self,
        purpose: str,
        estimate_usd: Decimal,
        budget_usd: Decimal,
        *,
        provider: str | None = None,
        model_id: str | None = None,
    ) -> Any: ...

    def release(self, reservation_id: Any) -> None: ...


@runtime_checkable
class SettlingLedger(Protocol):
    """Records the actual spend and releases its reservation in ONE atomic step; if it raises,
    neither happened and the reservation stays (conservative)."""

    def record_and_release(self, entry: LedgerEntry, reservation_id: Any) -> None: ...


# Process-wide reservation registry for ledgers WITHOUT durable reservations (InMemoryLedger in
# unit tests): every BudgetGuard in this process shares one lock and one in-flight total, so two
# guards can never both spend the same remaining budget. With a ReservingLedger (the DB ledger)
# reservations are rows, so API and worker processes cannot jointly overspend either.
_RESERVATION_LOCK = threading.Lock()
_reserved_in_flight = Decimal(0)


def reserved_in_flight() -> Decimal:
    with _RESERVATION_LOCK:
        return _reserved_in_flight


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
        retain_reservation: bool = False,
    ) -> None:
        """retain_reservation: do not release/settle the reservation; hand it to the caller via
        take_held_reservation() so it can be settled in the caller's own ledger transaction
        (research runner: attempt row + terminal write + release commit together)."""
        self._retain = retain_reservation
        self._tls = threading.local()
        self._inner = inner
        self._ledger = ledger
        self._enabled = hosted_enabled
        self._budget = Decimal(str(budget_usd))
        self._prices = prices or {}
        self._purpose = purpose
        self._project_id = project_id
        self._run_id = experiment_run_id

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

    def take_held_reservation(self) -> HeldReservation | None:
        held: HeldReservation | None = getattr(self._tls, "held", None)
        self._tls.held = None
        return held

    def _finish(self, entry: LedgerEntry, reservation_id: Any, reserved: Decimal) -> None:
        """Record the attempt and settle its reservation. The reservation is released only
        together with (or after) a SUCCESSFUL ledger write; a failed write leaves it held (#4)."""
        global _reserved_in_flight
        if reservation_id is not None:
            if self._retain:
                self._tls.held = HeldReservation(reservation_id, reserved)
                self._ledger.record(entry)
            elif isinstance(self._ledger, SettlingLedger):
                self._ledger.record_and_release(entry, reservation_id)
            else:
                assert isinstance(self._ledger, ReservingLedger)
                self._ledger.record(entry)
                self._ledger.release(reservation_id)
            return
        self._ledger.record(entry)
        if reserved:
            with _RESERVATION_LOCK:
                _reserved_in_flight -= reserved

    def complete_structured(
        self, request: StructuredRequest, *, attempt_no: int = 1
    ) -> LlmResponse:
        global _reserved_in_flight
        reserved = Decimal(0)
        reservation_id: Any = None
        if self.is_hosted:
            try:
                if not self._enabled:
                    raise BudgetExceededError("hosted LLM calls are disabled (opt-in)")
                estimate = self.estimate_cost_usd(request)
                if isinstance(self._ledger, ReservingLedger):
                    reservation_id = self._ledger.reserve(
                        self._purpose.value,
                        estimate,
                        self._budget,
                        provider=self.config.provider,
                        model_id=self.config.model_id,
                    )
                    reserved = estimate
                else:
                    with _RESERVATION_LOCK:
                        spent = self._ledger.hosted_spend_usd()
                        if spent + _reserved_in_flight + estimate > self._budget:
                            raise BudgetExceededError(
                                f"hosted budget exceeded: spent {spent} + reserved "
                                f"{_reserved_in_flight} + estimate {estimate} > cap "
                                f"{self._budget} USD"
                            )
                        _reserved_in_flight += estimate
                        reserved = estimate
            except BudgetExceededError as e:
                self._ledger.record(
                    self._entry(
                        "budget_refused", attempt_no, failure_kind=FailureKind.INFRA, error=str(e)
                    )
                )
                raise
        try:
            resp = self._inner.complete_structured(request)
        except LlmCallError as e:
            outcome = (
                "budget_refused"
                if isinstance(e, BudgetExceededError)
                else "infra_failure"
                if e.kind is FailureKind.INFRA
                else "model_failure"
            )
            # A timeout after send / 5xx / unreadable reply may still have been billed:
            # charge the pessimistic estimate until reconciled with the provider.
            charged = reserved if (reserved and e.possibly_billed) else None
            self._finish(
                self._entry(
                    outcome, attempt_no, failure_kind=e.kind, error=str(e), cost_usd=charged
                ),
                reservation_id,
                reserved,
            )
            raise
        except Exception as e:
            # Unknown adapter failure: the request may have been sent. Charge, never forget.
            self._finish(
                self._entry(
                    "infra_failure",
                    attempt_no,
                    failure_kind=FailureKind.INFRA,
                    error=f"{type(e).__name__}: {e}",
                    cost_usd=reserved or None,
                ),
                reservation_id,
                reserved,
            )
            raise
        cost = resp.cost_usd
        if self.is_hosted and cost is None:
            cost = reserved  # usage unknown: charge the pessimistic estimate
        self._finish(
            self._entry(
                "model_failure" if resp.parse_error else "ok",
                attempt_no,
                failure_kind=FailureKind.MODEL if resp.parse_error else None,
                error=resp.parse_error,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                cost_usd=cost,
                latency_ms=resp.latency_ms,
            ),
            reservation_id,
            reserved,
        )
        return resp
