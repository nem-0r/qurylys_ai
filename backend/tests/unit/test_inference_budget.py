import threading
from decimal import Decimal

import pytest

from qurylys.core.config import ModelPrice
from qurylys.inference.base import (
    BudgetExceededError,
    LlmCallError,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.budget import BudgetGuard, InMemoryLedger
from qurylys.inference.mock import MockLlm, timeout_error

REQ = StructuredRequest(system="s" * 30, user="u" * 30, json_schema={"type": "object"})
CFG = ModelConfig(provider="mock", model_id="m", max_output_tokens=1000)
# estimate ~= (~40 chars/3 + 1) * 1/1e6 + 1000 * 1/1e6 ~= 0.001014 USD
PRICES = {"m": ModelPrice(input_per_1m=Decimal(1), output_per_1m=Decimal(1))}


def guard(inner, ledger, *, enabled=True, budget="1"):
    return BudgetGuard(inner, ledger, hosted_enabled=enabled, budget_usd=budget, prices=PRICES)


def hosted_mock(**kw) -> MockLlm:
    return MockLlm(CFG, is_hosted=True, default={"a": 1}, **kw)


def test_local_call_ledgered_without_budget_checks() -> None:
    led = InMemoryLedger()
    g = guard(MockLlm(CFG, default={"a": 1}), led, enabled=False, budget="0")
    g.complete_structured(REQ)
    assert [e.outcome for e in led.entries] == ["ok"] and not led.entries[0].is_hosted


def test_hosted_disabled_refused_and_ledgered() -> None:
    led = InMemoryLedger()
    inner = hosted_mock()
    with pytest.raises(BudgetExceededError, match="disabled"):
        guard(inner, led, enabled=False).complete_structured(REQ)
    assert inner.calls == [] and led.entries[0].outcome == "budget_refused"


def test_refusal_at_cap() -> None:
    led = InMemoryLedger()
    inner = hosted_mock(cost_usd=Decimal("0.0005"))
    g = guard(inner, led, budget="0.0015")
    g.complete_structured(REQ)  # est 0.001014 <= 0.0015
    with pytest.raises(BudgetExceededError):  # 0.0005 + 0.001014 > 0.0015
        g.complete_structured(REQ)
    assert [e.outcome for e in led.entries] == ["ok", "budget_refused"]
    assert len(inner.calls) == 1


def test_unknown_price_refused() -> None:
    led = InMemoryLedger()
    g = BudgetGuard(hosted_mock(), led, hosted_enabled=True, budget_usd=1, prices={})
    with pytest.raises(BudgetExceededError):
        g.complete_structured(REQ)
    assert led.entries[0].outcome == "budget_refused"


def test_failures_and_model_failures_ledgered() -> None:
    led = InMemoryLedger()
    g = guard(hosted_mock(queue=[timeout_error(), "garbage"]), led)
    with pytest.raises(LlmCallError):
        g.complete_structured(REQ)
    g.complete_structured(REQ, attempt_no=2)
    assert [e.outcome for e in led.entries] == ["infra_failure", "model_failure"]
    assert led.entries[1].attempt_no == 2


def test_unknown_cost_charged_at_estimate() -> None:
    led = InMemoryLedger()
    guard(hosted_mock(cost_usd=None), led).complete_structured(REQ)
    assert led.entries[0].cost_usd and led.entries[0].cost_usd > 0


def test_concurrent_calls_cannot_jointly_overspend() -> None:
    led = InMemoryLedger()
    gate = threading.Barrier(8)

    class Slow(MockLlm):
        def complete_structured(self, request):
            gate_wait()
            return super().complete_structured(request)

    done = threading.Event()

    def gate_wait() -> None:
        done.wait(0.2)  # keep calls in flight so reservations overlap

    inner = Slow(CFG, is_hosted=True, default={"a": 1}, cost_usd=Decimal("0.001"))
    g = guard(inner, led, budget="0.0035")  # fits 3 calls of est 0.001014
    results: list[str] = []

    def run() -> None:
        gate.wait()
        try:
            g.complete_structured(REQ)
            results.append("ok")
        except BudgetExceededError:
            results.append("refused")

    ts = [threading.Thread(target=run) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results.count("ok") == 3 and results.count("refused") == 5
    assert led.hosted_spend_usd() <= Decimal("0.0035")
    assert len(led.entries) == 8
