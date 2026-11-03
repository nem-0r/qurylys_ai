"""GuardedChat: the ONLY way the agent talks to a chat model.

Every call is routed through inference.BudgetGuard (reserve -> call -> ledger, purpose=chat).
The raw LangChain model is private to this object; AgentRunner accepts nothing else, so a
hosted call cannot skip the budget guard or the ledger. Hidden retries are disabled in the
factory (max_retries=0) because a retry inside the SDK would be an unledgered paid call.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.tools import BaseTool

from qurylys.core.config import ModelPrice
from qurylys.inference.base import (
    CallPurpose,
    LedgerWriter,
    LlmCallError,
    LlmResponse,
    ModelConfig,
    StructuredRequest,
)
from qurylys.inference.budget import BudgetGuard
from qurylys.inference.openai_compat import compute_cost_usd


def message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict) and b.get("type") == "text":
                parts.append(str(b.get("text", "")))
        return "".join(parts)
    return str(content)


class _ChatProvider:
    """Adapts a LangChain chat model to the LlmProvider protocol BudgetGuard wraps."""

    def __init__(
        self,
        model: BaseChatModel,
        config: ModelConfig,
        is_hosted: bool,
        price: ModelPrice | None,
    ) -> None:
        self._model = model
        self._config = config
        self._is_hosted = is_hosted
        self._price = price
        self.pending: list[BaseMessage] = []
        self.pending_tools: Sequence[BaseTool] = ()
        self.last: AIMessage | None = None
        self.cost_total = Decimal(0)

    @property
    def config(self) -> ModelConfig:
        return self._config

    @property
    def is_hosted(self) -> bool:
        return self._is_hosted

    def complete_structured(self, request: StructuredRequest) -> LlmResponse:
        start = time.monotonic()
        try:
            bound = (
                self._model.bind_tools(list(self.pending_tools))
                if self.pending_tools
                else self._model
            )
            msg = bound.invoke(self.pending)
        except LlmCallError:
            raise
        except Exception as e:  # SDK/network errors -> infra failure (ledgered by the guard)
            # SDK errors are opaque: the request may have been sent and billed (hosted only).
            raise LlmCallError(
                f"{type(e).__name__}: chat model call failed", possibly_billed=self._is_hosted
            ) from e
        if not isinstance(msg, AIMessage):
            raise LlmCallError("chat model returned a non-AI message")
        self.last = msg
        usage: dict[str, Any] = dict(msg.usage_metadata or {})
        in_tok = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        cost: Decimal | None = None
        if not self._is_hosted:
            cost = Decimal(0)
        elif self._price is not None and in_tok is not None and out_tok is not None:
            cost = compute_cost_usd(self._price, int(in_tok), int(out_tok))
        self.cost_total += cost or Decimal(0)
        return LlmResponse(
            raw_text=message_text(msg.content),
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=int((time.monotonic() - start) * 1000),
            cost_usd=cost,
        )


class GuardedChat:
    def __init__(
        self,
        model: BaseChatModel,
        config: ModelConfig,
        ledger: LedgerWriter,
        *,
        is_hosted: bool,
        hosted_enabled: bool,
        budget_usd: Decimal | float,
        prices: dict[str, ModelPrice] | None = None,
        project_id: str | None = None,
    ) -> None:
        self._provider = _ChatProvider(
            model, config, is_hosted, (prices or {}).get(config.model_id)
        )
        self._guard = BudgetGuard(
            self._provider,
            ledger,
            hosted_enabled=hosted_enabled,
            budget_usd=budget_usd,
            prices=prices,
            purpose=CallPurpose.CHAT,
            project_id=project_id,
        )
        self.calls = 0

    @property
    def config(self) -> ModelConfig:
        return self._provider.config

    @property
    def is_hosted(self) -> bool:
        return self._provider.is_hosted

    @property
    def cost_usd(self) -> Decimal:
        """Known cost of completed calls (hosted calls with unknown usage excluded)."""
        return self._provider.cost_total

    def invoke(self, messages: list[BaseMessage], tools: Sequence[BaseTool]) -> AIMessage:
        """Raises BudgetExceededError (refused, nothing sent) or LlmCallError (infra)."""
        self._provider.pending = messages
        self._provider.pending_tools = tools
        self._provider.last = None
        request = StructuredRequest(
            system="",
            user="\n".join(message_text(m.content) for m in messages),
            json_schema={t.name: t.args for t in tools},
            schema_name="chat",
        )
        self.calls += 1
        self._guard.complete_structured(request)
        assert self._provider.last is not None
        return self._provider.last
