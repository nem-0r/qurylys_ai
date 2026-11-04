"""Hosted chat calls cannot bypass BudgetGuard / ledger."""

from decimal import Decimal

import pytest

from qurylys.agents.eval_tool_calling import PROJECT_P, build_backend
from qurylys.agents.guard import GuardedChat
from qurylys.agents.model import build_chat_model
from qurylys.agents.runner import AgentFailure, AgentRunner
from qurylys.agents.testing import ScriptedChatModel, ai
from qurylys.agents.tools import ToolRuntime
from qurylys.core.config import ModelPrice, Settings
from qurylys.inference.base import BudgetExceededError, LedgerEntry, ModelConfig
from qurylys.inference.budget import InMemoryLedger

PRICES = {"hosted-x": ModelPrice(input_per_1m=Decimal(1), output_per_1m=Decimal(2))}
CFG = ModelConfig(provider="openai_compatible", model_id="hosted-x", max_output_tokens=100)


def hosted(
    script: list[object],
    *,
    enabled: bool = True,
    budget: float = 1.0,
    ledger: InMemoryLedger | None = None,
    prices: dict[str, ModelPrice] | None = PRICES,
) -> tuple[GuardedChat, ScriptedChatModel, InMemoryLedger]:
    model = ScriptedChatModel.from_script(script)  # type: ignore[arg-type]
    led = ledger or InMemoryLedger()
    chat = GuardedChat(
        model,
        CFG,
        led,
        is_hosted=True,
        hosted_enabled=enabled,
        budget_usd=budget,
        prices=prices,
        project_id=PROJECT_P,
    )
    return chat, model, led


def run(chat: GuardedChat) -> object:
    return AgentRunner(chat, ToolRuntime(build_backend()), project_id=PROJECT_P).run("q")


def test_over_budget_refuses_before_any_call() -> None:
    ledger = InMemoryLedger()
    ledger.record(
        LedgerEntry(
            purpose="research",
            config=CFG,
            is_hosted=True,
            outcome="ok",  # type: ignore[arg-type]
            cost_usd=Decimal("0.999999"),
        )
    )
    chat, model, _ = hosted([ai("hi")], budget=1.0, ledger=ledger)
    with pytest.raises(AgentFailure) as ei:
        run(chat)
    assert ei.value.kind == "budget"
    assert model.invocations == 0  # nothing was sent
    last = ledger.entries[-1]
    assert (last.outcome, last.purpose.value, last.project_id) == (
        "budget_refused",
        "chat",
        PROJECT_P,
    )


def test_hosted_disabled_is_refused() -> None:
    chat, model, ledger = hosted([ai("hi")], enabled=False)
    with pytest.raises(AgentFailure) as ei:
        run(chat)
    assert ei.value.kind == "budget" and model.invocations == 0
    assert ledger.entries[0].outcome == "budget_refused"


def test_hosted_without_price_is_refused() -> None:
    chat, model, _ = hosted([ai("hi")], prices={})
    with pytest.raises(AgentFailure):
        run(chat)
    assert model.invocations == 0


def test_hosted_call_is_ledgered_with_cost() -> None:
    chat, model, ledger = hosted([ai("Юридических выводов не делаю.", tokens=(1000, 500))])
    res = run(chat)
    assert model.invocations == 1
    e = ledger.entries[-1]
    assert (e.outcome, e.is_hosted, e.purpose.value) == ("ok", True, "chat")
    assert e.cost_usd == Decimal("0.002")  # 1000*1/1M + 500*2/1M
    assert res.usage.cost_usd == "0.002"  # type: ignore[attr-defined]


def test_budget_exhausted_mid_conversation_stops_next_call() -> None:
    # estimate per call is large relative to cap -> second iteration is refused
    chat, model, ledger = hosted(
        [ai("", [("search_norms", {"query": "x"})], tokens=(100, 50)), ai("done")],
        budget=0.0005,
    )
    with pytest.raises(AgentFailure) as ei:
        run(chat)
    assert ei.value.kind == "budget"
    assert model.invocations <= 1
    assert ledger.hosted_spend_usd() >= 0


def test_every_model_invocation_has_a_ledger_row() -> None:
    chat, model, ledger = hosted(
        [ai("", [("search_norms", {"query": "x"})]), ai("не найдено в документах")], budget=10
    )
    run(chat)
    ok_rows = [e for e in ledger.entries if e.outcome == "ok"]
    assert model.invocations == len(ok_rows) == 2


def test_no_public_path_to_raw_model() -> None:
    chat, *_ = hosted([ai("x")])
    assert not any(isinstance(v, ScriptedChatModel) for v in vars(chat).values())
    with pytest.raises(TypeError):
        AgentRunner(ScriptedChatModel.from_script([]), ToolRuntime(build_backend()), project_id="p")  # type: ignore[arg-type]
    assert issubclass(BudgetExceededError, Exception)


def test_chat_openai_built_without_hidden_retries_and_with_our_endpoint() -> None:
    s = Settings(
        hosted_llm_enabled=True,
        hosted_llm_api_key="k",  # type: ignore[arg-type]
        hosted_llm_base_url="https://llm.example/v1",
        hosted_llm_allowed_hosts=["llm.example"],
    )
    model, is_hosted = build_chat_model(CFG, s)
    assert is_hosted is True
    assert model.max_retries == 0  # type: ignore[attr-defined]
    assert str(model.openai_api_base) == "https://llm.example/v1"  # type: ignore[attr-defined]
    local, hosted_flag = build_chat_model(ModelConfig(provider="ollama", model_id="qwen3"), s)
    assert hosted_flag is False
    assert str(local.openai_api_base).endswith(":11434/v1")  # type: ignore[attr-defined]
