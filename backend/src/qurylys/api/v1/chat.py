"""POST /projects/{id}/chat — synchronous Document Assistant turn (BP-07)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session, sessionmaker

from qurylys.agents.data import SqlAgentData
from qurylys.agents.guard import GuardedChat
from qurylys.agents.model import ChatSettings, build_guarded_chat
from qurylys.agents.runner import AgentFailure, AgentRunner
from qurylys.agents.schemas import ChatAnswer
from qurylys.agents.tools import ToolRuntime
from qurylys.agents.trace import CompositeTraceSink, InMemoryTraceSink, JsonlTraceSink, TraceSink
from qurylys.api.errors import ApiProblem
from qurylys.api.limits import acquire_heavy_slot
from qurylys.api.v1.projects import get_project_or_404
from qurylys.core.config import Settings, get_settings
from qurylys.db.session import SessionLocal, get_db
from qurylys.inference.base import LedgerWriter, LlmCallError, ModelConfig
from qurylys.research.ledger import DbLedgerWriter
from qurylys.retrieval.embedder import E5Embedder, Embedder
from qurylys.retrieval.store import QdrantIndex

router = APIRouter(tags=["chat"])
Db = Annotated[Session, Depends(get_db)]

ChatFactory = Callable[[ModelConfig, Settings, LedgerWriter, str, bool], GuardedChat]


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    conversation_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")


@lru_cache
def get_chat_settings() -> ChatSettings:
    return ChatSettings()


@lru_cache
def _ledger() -> DbLedgerWriter:
    return DbLedgerWriter(SessionLocal)


def get_chat_ledger() -> LedgerWriter:
    return _ledger()


def get_chat_factory() -> ChatFactory:
    def factory(
        config: ModelConfig, settings: Settings, ledger: LedgerWriter, pid: str, hosted_ok: bool
    ) -> GuardedChat:
        return build_guarded_chat(
            config, settings, ledger, project_id=pid, project_allows_hosted=hosted_ok
        )

    return factory


@lru_cache
def _index(url: str) -> QdrantIndex:
    return QdrantIndex(url=url)


@lru_cache
def _embedder() -> E5Embedder:
    return E5Embedder()


def get_index(cs: Annotated[ChatSettings, Depends(get_chat_settings)]) -> QdrantIndex:
    return _index(cs.qdrant_url)


def get_embedder() -> Embedder:
    return _embedder()


@lru_cache
def _trace_sink(path: str | None) -> TraceSink:
    mem = InMemoryTraceSink()
    return CompositeTraceSink(mem, JsonlTraceSink(Path(path))) if path else mem


def get_trace_sink(cs: Annotated[ChatSettings, Depends(get_chat_settings)]) -> TraceSink:
    return _trace_sink(cs.trace_path)


@router.post("/projects/{project_id}/chat", response_model=ChatAnswer)
def chat(
    project_id: uuid.UUID,
    body: ChatRequest,
    db: Db,
    cs: Annotated[ChatSettings, Depends(get_chat_settings)],
    settings: Annotated[Settings, Depends(get_settings)],
    ledger: Annotated[LedgerWriter, Depends(get_chat_ledger)],
    factory: Annotated[ChatFactory, Depends(get_chat_factory)],
    index: Annotated[QdrantIndex, Depends(get_index)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    trace: Annotated[TraceSink, Depends(get_trace_sink)],
) -> ChatAnswer:
    project = get_project_or_404(db, project_id)
    hosted_ok = project.allow_hosted_llm
    engine = db.get_bind()
    # B3 #17: the request session is only needed for this lookup. Release its connection NOW so
    # the (slow) model turn holds no DB transaction; tool calls open short sessions of their own.
    db.close()
    config = cs.model_config_or_none()
    if config is None:
        raise ApiProblem(
            503,
            "model-not-configured",
            "No chat model configured",
            "Set QURYLYS_CHAT_PROVIDER and QURYLYS_CHAT_MODEL_ID",
        )
    try:
        chat_model = factory(config, settings, ledger, str(project_id), hosted_ok)
    except (LlmCallError, ValueError) as e:
        raise ApiProblem(503, "model-not-configured", "Chat model unavailable", str(e)) from e
    # Short session per tool call (an abandoned, timed-out turn keeps running after the request).
    data = SqlAgentData(
        sessionmaker(bind=engine, expire_on_commit=False),
        project_id,
        index=index,
        embedder=embedder,
    )
    runner = AgentRunner(
        chat_model,
        ToolRuntime(data),
        project_id=str(project_id),
        max_iterations=cs.max_iterations,
        total_timeout_s=cs.total_timeout_s,
        trace=trace,
    )
    # The slot belongs to the computation, not to the request: after a deadline the client gets
    # its partial answer but the slot is freed only when the worker thread really ends.
    release_slot = acquire_heavy_slot("chat", settings.max_concurrent_chats)

    def finished() -> None:
        release_slot()

    try:
        return runner.run(body.message, conversation_id=body.conversation_id, on_finished=finished)
    except AgentFailure as f:
        extra = {
            "tool_trace": [t.model_dump(mode="json") for t in f.tool_trace],
            "model": f.model,
        }
        if f.kind == "budget":
            raise ApiProblem(
                429, "budget-exceeded", "Hosted LLM budget exceeded", str(f), **extra
            ) from f
        raise ApiProblem(503, "model-unavailable", "Chat model call failed", str(f), **extra) from f
