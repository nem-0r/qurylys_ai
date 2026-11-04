"""Finding #18: chat has a hard wall-clock deadline even when a model call hangs."""

import threading
import time
from typing import Any

import pytest
from langchain_core.messages import BaseMessage

from qurylys.agents.eval_tool_calling import PROJECT_P, build_backend
from qurylys.agents.guard import GuardedChat
from qurylys.agents.runner import AgentRunner
from qurylys.agents.testing import ScriptedChatModel, ai
from qurylys.agents.tools import ToolRuntime
from qurylys.inference.base import ModelConfig
from qurylys.inference.budget import InMemoryLedger


class HangingModel(ScriptedChatModel):
    release: Any = None

    def _generate(self, messages: list[BaseMessage], *a: Any, **kw: Any) -> Any:
        assert self.release.wait(20)
        return super()._generate(messages, *a, **kw)


def runner_with(model: ScriptedChatModel, **kw: Any) -> AgentRunner:
    chat = GuardedChat(
        model,
        ModelConfig(provider="ollama", model_id="fake"),
        InMemoryLedger(),
        is_hosted=False,
        hosted_enabled=False,
        budget_usd=0,
        project_id=PROJECT_P,
    )
    return AgentRunner(chat, ToolRuntime(build_backend()), project_id=PROJECT_P, **kw)


def test_hanging_model_call_does_not_outlive_the_deadline() -> None:
    release = threading.Event()
    model = HangingModel.from_script([ai("never")])
    model.release = release
    r = runner_with(model, total_timeout_s=0.5)
    t = time.monotonic()
    try:
        res = r.run("q")
    finally:
        release.set()
    assert time.monotonic() - t < 3
    assert "timeout" in res.warnings
    assert "время" in res.answer


def test_cancelled_run_does_not_start_another_model_call() -> None:
    release = threading.Event()
    model = HangingModel.from_script(
        [ai("", [("get_extracted_fields", {"document_id": "x"})]), ai("late answer")]
    )
    model.release = release
    r = runner_with(model, total_timeout_s=0.3)
    res = r.run("q")
    assert "timeout" in res.warnings
    release.set()
    time.sleep(0.5)  # orphaned thread wakes up: it must notice the cancel, not call the model again
    assert model.invocations <= 1


def test_normal_run_unaffected_and_exceptions_propagate() -> None:
    res = runner_with(
        ScriptedChatModel.from_script([ai("Уточните, пожалуйста, номер документа?")]),
        total_timeout_s=5,
    ).run("q")
    assert res.answer == "Уточните, пожалуйста, номер документа?" and res.warnings == []
    from qurylys.agents.runner import AgentFailure
    from qurylys.inference.base import LlmCallError

    class Boom(ScriptedChatModel):
        def _generate(self, *a: Any, **kw: Any) -> Any:
            raise LlmCallError("down")

    with pytest.raises(AgentFailure):
        runner_with(Boom.from_script([]), total_timeout_s=5).run("q")


def test_chat_model_client_timeout_never_exceeds_total_deadline() -> None:
    from qurylys.agents.model import ChatSettings

    cs = ChatSettings(provider="ollama", model_id="m", timeout_s=120, total_timeout_s=30)
    cfg = cs.model_config_or_none()
    assert cfg is not None and cfg.timeout_s == 30
