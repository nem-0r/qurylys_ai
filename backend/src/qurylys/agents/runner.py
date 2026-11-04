# ruff: noqa: RUF001
"""Tool-calling loop (LangChain messages, manual loop: bounded, traceable, no hidden state)."""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage

from qurylys.agents.answer_checks import (
    RETRY_NUDGE,
    UNGROUNDED_FALLBACK,
    needs_tool_retry,
    normalize_citations,
    unsupported_fallback,
)
from qurylys.agents.grounding import looks_like_injection, strip_list_markers, ungrounded_numbers
from qurylys.agents.guard import GuardedChat, message_text
from qurylys.agents.prompts import SYSTEM_PROMPT
from qurylys.agents.schemas import ChatAnswer, Citation, ToolTraceEntry, Usage
from qurylys.agents.tools import ToolRuntime
from qurylys.agents.trace import TraceSink
from qurylys.inference.base import BudgetExceededError, LlmCallError

DEFAULT_MAX_ITERATIONS = 6
DEFAULT_TOTAL_TIMEOUT_S = 60.0
MAX_TOOL_CALLS = 12
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_REF = re.compile(r"\bS(\d+)\b")


class AgentFailure(Exception):
    """Turn could not produce an answer. Carries the partial trace (BP-07 F3)."""

    def __init__(
        self,
        kind: str,
        message: str,
        *,
        tool_trace: list[ToolTraceEntry],
        usage: Usage,
        model: str,
    ) -> None:
        super().__init__(message)
        self.kind = kind  # budget | provider
        self.tool_trace = tool_trace
        self.usage = usage
        self.model = model


class AgentRunner:
    def __init__(
        self,
        chat: GuardedChat,
        runtime: ToolRuntime,
        *,
        project_id: str,
        max_iterations: int = DEFAULT_MAX_ITERATIONS,
        total_timeout_s: float = DEFAULT_TOTAL_TIMEOUT_S,
        trace: TraceSink | None = None,
    ) -> None:
        if not isinstance(chat, GuardedChat):  # raw models must never reach the loop
            raise TypeError("AgentRunner requires a GuardedChat (budget/ledger enforced)")
        self._chat = chat
        self._rt = runtime
        self._project_id = project_id
        self._max_iter = max_iterations
        self._timeout = total_timeout_s
        self._trace = trace

    def run(
        self,
        message: str,
        *,
        conversation_id: str | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> ChatAnswer:
        """Hard deadline (#18): the loop runs in a worker thread and the caller waits at most
        `total_timeout_s`. On expiry the loop is flagged cancelled (it stops before its next
        model/tool call; an in-flight HTTP call is bounded by the client timeout, which is
        capped to the same total) and a partial, clearly marked answer is returned.

        `on_finished` runs when the loop thread has REALLY ended (also after a deadline already
        answered the client): the caller releases the concurrency slot / request-scoped
        resources there, so an abandoned computation keeps owning them until it is gone."""
        conv = conversation_id or str(uuid.uuid4())
        trace: list[ToolTraceEntry] = []
        usage = Usage()
        cancelled = threading.Event()
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chat-turn")

        def work() -> ChatAnswer:
            try:
                return self._run_loop(message, conv, trace, usage, cancelled)
            finally:
                if on_finished is not None:
                    on_finished()

        try:
            future = pool.submit(work)
        except BaseException:
            if on_finished is not None:
                on_finished()
            raise
        try:
            return future.result(timeout=self._timeout)
        except FutureTimeout:
            cancelled.set()
            self._fill_usage(usage)
            return self._timeout_answer(conv, list(trace), usage)
        finally:
            pool.shutdown(wait=False)

    def _timeout_answer(self, conv: str, trace: list[ToolTraceEntry], usage: Usage) -> ChatAnswer:
        return ChatAnswer(
            conversation_id=conv,
            answer="Не удалось завершить ответ: превышено время ответа. "
            "Трассировка вызовов приложена.",
            tool_trace=trace,
            model=self._chat.config.model_id,
            usage=usage,
            warnings=["timeout"],
        )

    def _run_loop(
        self,
        message: str,
        conv: str,
        trace: list[ToolTraceEntry],
        usage: Usage,
        cancelled: threading.Event,
    ) -> ChatAnswer:
        started = time.monotonic()
        tools = self._rt.langchain_tools()
        messages: list[BaseMessage] = [SystemMessage(SYSTEM_PROMPT)]
        catalog = self._rt.document_catalog()
        if catalog:
            messages.append(SystemMessage(catalog))
        messages.append(HumanMessage(message))
        citations: dict[str, Citation] = {}
        tool_texts: list[str] = [message]
        warnings: list[str] = []
        final_text: str | None = None
        invalid_calls = 0
        executed = 0
        stop_reason: str | None = None
        nudged = False

        def fail(kind: str, msg: str) -> AgentFailure:
            return AgentFailure(
                kind, msg, tool_trace=trace, usage=usage, model=self._chat.config.model_id
            )

        for it in range(self._max_iter):
            if cancelled.is_set() or time.monotonic() - started > self._timeout:
                stop_reason = "timeout"
                break
            try:
                ai = self._chat.invoke(messages, tools)
            except BudgetExceededError as e:
                self._fill_usage(usage)
                raise fail("budget", str(e)) from e
            except LlmCallError as e:
                self._fill_usage(usage)
                raise fail("provider", str(e)) from e
            usage.model_calls += 1
            um: dict[str, Any] = dict(ai.usage_metadata or {})
            usage.input_tokens += int(um.get("input_tokens", 0))
            usage.output_tokens += int(um.get("output_tokens", 0))
            messages.append(ai)

            calls: list[dict[str, Any]] = [
                {"name": c["name"], "args": c["args"], "id": c.get("id") or f"call_{i}"}
                for i, c in enumerate(ai.tool_calls)
            ]
            for j, bad in enumerate(ai.invalid_tool_calls):
                calls.append(
                    {
                        "name": bad.get("name") or "?",
                        "args": None,
                        "id": bad.get("id") or f"bad_{j}",
                        "malformed": True,
                    }
                )
            if not calls:
                final_text = message_text(ai.content)
                # grounding gate: one forced retry when the turn ended without any tool call
                # (bounded: needs a spare iteration, so max_iterations/deadline stay intact)
                if (
                    not nudged
                    and it < self._max_iter - 1
                    and needs_tool_retry(_THINK.sub("", final_text).strip(), executed)
                ):
                    nudged = True
                    warnings.append("grounding_retry")
                    final_text = None
                    messages.append(HumanMessage(RETRY_NUDGE))
                    continue
                break

            for c in calls:
                if cancelled.is_set():
                    stop_reason = "timeout"
                    break
                if c.get("malformed"):
                    ex = self._rt.execute("__malformed__", None)
                elif executed >= MAX_TOOL_CALLS:
                    ex = self._rt.execute("__too_many_calls__", None)
                else:
                    ex = self._rt.execute(c["name"], c["args"])
                    executed += 1
                entry = ToolTraceEntry(
                    tool=c["name"],
                    args=c["args"] if isinstance(c["args"], dict) else {},
                    status=ex.trace_status,
                    duration_ms=ex.duration_ms,
                    result_summary=ex.summary,
                )
                trace.append(entry)
                if self._trace is not None:
                    self._trace.write(
                        project_id=self._project_id, conversation_id=conv, entry=entry
                    )
                if ex.trace_status == "rejected":
                    invalid_calls += 1
                for cit in ex.result.citations:
                    citations[cit.ref] = cit
                tool_texts.append(ex.rendered)
                if (
                    ex.tool != "calculate_boq_line"
                    and looks_like_injection(ex.rendered)
                    and "document_contains_instruction_like_text" not in warnings
                ):
                    warnings.append("document_contains_instruction_like_text")
                messages.append(
                    ToolMessage(
                        content=ex.rendered,
                        tool_call_id=c["id"],
                        name=c["name"],
                        status="error" if ex.result.status == "error" else "success",
                    )
                )
            if invalid_calls >= 2:  # BP-07 F2: one self-correction chance, then stop
                stop_reason = "invalid_tool_arguments"
                break
        else:
            stop_reason = "max_iterations"

        self._fill_usage(usage)
        if final_text is None:
            reason = {
                "timeout": "превышено время ответа",
                "invalid_tool_arguments": "некорректные вызовы инструментов",
                "max_iterations": f"достигнут лимит шагов ({self._max_iter})",
            }.get(stop_reason or "", "неизвестная причина")
            warnings.append(
                {"timeout": "timeout", "invalid_tool_arguments": "tool_arguments_invalid"}.get(
                    stop_reason or "", "max_iterations_reached"
                )
            )
            return ChatAnswer(
                conversation_id=conv,
                answer=f"Не удалось завершить ответ: {reason}. Трассировка вызовов приложена.",
                tool_trace=trace,
                model=self._chat.config.model_id,
                usage=usage,
                warnings=warnings,
            )

        answer = _THINK.sub("", final_text).strip()
        if not answer:
            answer = "не найдено в документах"
            warnings.append("empty_answer")
        if needs_tool_retry(answer, executed):  # still no tool evidence: no unsupported claim
            answer = unsupported_fallback(answer)
            warnings.append("no_tool_evidence")
        answer, cite_warnings = normalize_citations(answer, citations)
        warnings.extend(w for w in cite_warnings if w not in warnings)
        used = {int(n) for n in _REF.findall(answer)}
        known = {int(r[1:]): r for r in citations}
        unknown = sorted(used - known.keys())
        if unknown:
            warnings.append("unknown_citation_ref:" + ",".join(f"S{n}" for n in unknown))
        final_citations = [citations[known[n]] for n in sorted(used & known.keys())]
        if not final_citations and any(
            t.status == "ok" and t.tool != "calculate_boq_line" for t in trace
        ):
            warnings.append("answer_without_citations")
        bad_numbers = ungrounded_numbers(strip_list_markers(answer), tool_texts)
        verified = True
        if bad_numbers:
            # A4: a figure that no tool returned (nor the user wrote) is never shown as a fact:
            # the answer is replaced by a safe fallback and the turn is flagged unverified.
            warnings.append("ungrounded_numbers:" + ",".join(bad_numbers[:10]))
            warnings.append("answer_replaced_ungrounded_numbers")
            answer = UNGROUNDED_FALLBACK
            final_citations = []
            verified = False
        return ChatAnswer(
            conversation_id=conv,
            verified=verified,
            answer=answer,
            citations=final_citations,
            tool_trace=trace,
            model=self._chat.config.model_id,
            usage=usage,
            warnings=warnings,
        )

    def _fill_usage(self, usage: Usage) -> None:
        usage.cost_usd = format(self._chat.cost_usd, "f")


__all__ = ["AgentFailure", "AgentRunner"]
