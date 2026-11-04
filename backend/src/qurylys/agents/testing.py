"""Test doubles: scripted chat model and an in-memory, project-bound data backend."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from pydantic import Field

from qurylys.agents.data import DocumentMeta, FieldView, FindingsView, RetrievalError
from qurylys.retrieval.store import SearchHit


def ai(
    text: str = "",
    calls: Sequence[tuple[str, dict[str, Any]]] = (),
    *,
    tokens: tuple[int, int] = (10, 5),
) -> AIMessage:
    """Scripted assistant turn: optional tool calls (name, args) and usage metadata."""
    return AIMessage(
        content=text,
        tool_calls=[
            {"name": n, "args": a, "id": f"call_{i}_{n}", "type": "tool_call"}
            for i, (n, a) in enumerate(calls)
        ],
        usage_metadata={
            "input_tokens": tokens[0],
            "output_tokens": tokens[1],
            "total_tokens": tokens[0] + tokens[1],
        },
    )


class ScriptedChatModel(GenericFakeChatModel):
    """GenericFakeChatModel + no-op bind_tools; records every prompt it receives."""

    seen: list[list[BaseMessage]] = Field(default_factory=list)
    invocations: int = 0

    @classmethod
    def from_script(cls, script: Sequence[AIMessage | str]) -> ScriptedChatModel:
        return cls(messages=iter(list(script)))

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.invocations += 1
        self.seen.append(list(messages))
        return super()._generate(messages, stop, run_manager, **kwargs)


class InMemoryAgentData:
    """Mirrors the SQL/Qdrant behaviour: everything is filtered by the bound project id."""

    def __init__(
        self,
        project_id: str,
        *,
        documents: dict[str, dict[str, DocumentMeta]] | None = None,
        fields: dict[str, list[FieldView]] | None = None,
        project_hits: list[SearchHit] | None = None,
        norm_hits: list[SearchHit] | None = None,
        project_index_missing: bool = False,
        findings: FindingsView | None = None,
    ) -> None:
        self._findings = findings or FindingsView(validated=False)
        self.project_id = project_id
        self._docs = documents or {}  # project_id -> {document_id -> meta}
        self._fields = fields or {}  # document_id -> fields
        self._phits = project_hits or []
        self._nhits = norm_hits or []
        self._missing = project_index_missing
        self.queries: list[tuple[str, str, int]] = []

    def get_document(self, document_id: str) -> DocumentMeta | None:
        return self._docs.get(self.project_id, {}).get(document_id)

    def list_documents(self, limit: int = 20) -> list[DocumentMeta]:
        return list(self._docs.get(self.project_id, {}).values())[:limit]

    def get_fields(self, document_id: str) -> list[FieldView]:
        if self.get_document(document_id) is None:
            return []
        return list(self._fields.get(document_id, []))

    def search_project_docs(self, query: str, k: int) -> list[SearchHit]:
        self.queries.append(("project_docs", query, k))
        if self._missing:
            raise RetrievalError("not_indexed", "missing")
        return [h for h in self._phits if h.project_id == self.project_id][:k]

    def search_norms(self, query: str, k: int) -> list[SearchHit]:
        self.queries.append(("norms", query, k))
        return self._nhits[:k]

    def list_findings(
        self,
        *,
        status: str | None = None,
        severity: str | None = None,
        category: str | None = None,
        offset: int = 0,
        limit: int = 10,
    ) -> FindingsView:
        self.queries.append(("findings", f"{status}/{severity}/{category}", limit))
        if not self._findings.validated:
            return self._findings
        rows = [
            f
            for f in self._findings.items
            if (status is None or f.status == status)
            and (severity is None or f.severity == severity)
            and (category is None or f.category == category)
        ]
        return self._findings.model_copy(
            update={"total": len(rows), "offset": offset, "items": rows[offset : offset + limit]}
        )
