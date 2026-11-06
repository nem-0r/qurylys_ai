"""POST /projects/{id}/chat — synchronous Document Assistant turn (BP-07)."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from qurylys.agents.data import SqlAgentData
from qurylys.agents.guard import GuardedChat
from qurylys.agents.history import append_terminal, claim_turn, conversation_or_404, public_snapshot
from qurylys.agents.model import ChatSettings, build_guarded_chat
from qurylys.agents.runner import AgentFailure, AgentRunner
from qurylys.agents.schemas import ChatAnswer
from qurylys.agents.tools import ToolRuntime
from qurylys.agents.trace import CompositeTraceSink, InMemoryTraceSink, JsonlTraceSink, TraceSink
from qurylys.api.chat_dto import (
    ChatRequest,
    ConversationOut,
    ConversationsPage,
    HistoryPage,
    MessageOut,
)
from qurylys.api.errors import ApiProblem
from qurylys.api.limits import acquire_heavy_slot
from qurylys.api.v1.projects import get_project_or_404
from qurylys.core.config import Settings, get_settings
from qurylys.db.chat_models import ChatConversation, ChatMessage
from qurylys.db.session import SessionLocal, get_db
from qurylys.inference.base import LedgerWriter, LlmCallError, ModelConfig
from qurylys.research.ledger import DbLedgerWriter
from qurylys.retrieval.embedder import E5Embedder, Embedder
from qurylys.retrieval.store import QdrantIndex

router = APIRouter(tags=["chat"])
Db = Annotated[Session, Depends(get_db)]

ChatFactory = Callable[[ModelConfig, Settings, LedgerWriter, str, bool], GuardedChat]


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
    # Claim + user event are durable before inference, with no long DB transaction.
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    claim = claim_turn(db, project_id, body.conversation_id, body.request_id, body.message)
    db.close()
    if claim.terminal is not None:
        if claim.terminal_kind == "assistant":
            return ChatAnswer.model_validate(claim.terminal["answer"])
        problem = claim.terminal["problem"]
        raise ApiProblem(
            problem["status"],
            problem["slug"],
            problem["title"],
            **{k: problem[k] for k in ("tool_trace", "model") if k in problem},
        )
    started = time.monotonic()
    try:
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
        except (LlmCallError, ValueError) as exc:
            raise ApiProblem(503, "model-not-configured", "Chat model unavailable") from exc
        data = SqlAgentData(sf, project_id, index=index, embedder=embedder)
        runner = AgentRunner(
            chat_model,
            ToolRuntime(data),
            project_id=str(project_id),
            max_iterations=cs.max_iterations,
            total_timeout_s=cs.total_timeout_s,
            trace=trace,
        )
        release_slot = acquire_heavy_slot("chat", settings.max_concurrent_chats)
        try:
            answer = runner.run(
                body.message, conversation_id=claim.conversation_id, on_finished=release_slot
            )
        except AgentFailure as failure:
            extra: dict[str, Any] = {
                "tool_trace": [t.model_dump(mode="json") for t in failure.tool_trace],
                "model": failure.model,
            }
            if failure.kind == "budget":
                raise ApiProblem(
                    429, "budget-exceeded", "Hosted LLM budget exceeded", **extra
                ) from failure
            raise ApiProblem(
                503, "model-unavailable", "Chat model call failed", **extra
            ) from failure
    except ApiProblem as problem:
        # Only structured public details, never provider exception strings or secrets.
        safe = {"status": problem.status, "slug": problem.slug, "title": problem.title}
        # Sanitize partial trace by the same public DTO as a successful answer.
        if problem.extra.get("tool_trace"):
            partial = public_snapshot(
                ChatAnswer(
                    conversation_id=claim.conversation_id,
                    answer="",
                    model=problem.extra.get("model", "unknown"),
                    tool_trace=problem.extra["tool_trace"],
                )
            )
            safe.update(
                tool_trace=[t.model_dump(mode="json") for t in partial.tool_trace],
                model=partial.model,
            )
            problem.extra.update(tool_trace=safe["tool_trace"], model=partial.model)
        append_terminal(
            sf,
            claim,
            "error",
            {"problem": safe, "elapsed_ms": int((time.monotonic() - started) * 1000)},
        )
        raise
    except Exception:
        append_terminal(
            sf,
            claim,
            "error",
            {"problem": {"status": 500, "slug": "chat-failed", "title": "Chat turn failed"}},
        )
        raise
    answer = public_snapshot(answer)
    append_terminal(
        sf,
        claim,
        "assistant",
        {
            "answer": answer.model_dump(mode="json"),
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        },
    )
    return answer


@router.get("/projects/{project_id}/chat/conversations", response_model=ConversationsPage)
def list_conversations(
    project_id: uuid.UUID,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: uuid.UUID | None = None,
) -> ConversationsPage:
    get_project_or_404(db, project_id)
    stmt = select(ChatConversation).where(ChatConversation.project_id == project_id)
    if cursor is not None:
        stmt = stmt.where(ChatConversation.id < cursor)
    rows = list(db.scalars(stmt.order_by(ChatConversation.id.desc()).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    return ConversationsPage(
        items=[ConversationOut(id=r.public_id, created_at=r.created_at) for r in rows],
        next_cursor=rows[-1].id if more else None,
    )


@router.get(
    "/projects/{project_id}/chat/conversations/{conversation_id}/messages",
    response_model=HistoryPage,
)
def list_messages(
    project_id: uuid.UUID,
    conversation_id: str,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=50)] = 40,
    cursor: uuid.UUID | None = None,
) -> HistoryPage:
    get_project_or_404(db, project_id)
    conversation = conversation_or_404(db, project_id, conversation_id)
    stmt = select(ChatMessage).where(ChatMessage.conversation_id == conversation.id)
    if cursor is not None:
        stmt = stmt.where(ChatMessage.id < cursor)
    rows = list(db.scalars(stmt.order_by(ChatMessage.id.desc()).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    return HistoryPage(
        conversation_id=conversation.public_id,
        items=[
            MessageOut(
                id=r.id,
                request_id=r.request_id,
                kind=r.kind,
                text=r.text,
                payload=r.payload,
                created_at=r.created_at,
            )
            for r in reversed(rows)
        ],
        next_cursor=rows[-1].id if more else None,
    )
