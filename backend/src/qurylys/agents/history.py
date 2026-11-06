"""Short transactions for immutable chat history; never runs or replays a model.

request_id deduplicates an HTTP turn. A completed request replays its public snapshot;
changed text conflicts; a pending request is not executed again. A process crash may leave
an unresolved user event. An explicit retry must use a new request_id and may incur another
model charge: this is not an exactly-once billing protocol.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from qurylys.agents.schemas import ChatAnswer
from qurylys.agents.tools import (
    BoqLineArgs,
    DocumentIdArgs,
    EvidenceArgs,
    ListFindingsArgs,
    SearchArgs,
)
from qurylys.core.errors import ApiProblem
from qurylys.db.chat_models import ChatConversation, ChatMessage
from qurylys.db.models import Project

MAX_TURNS = 100
MAX_CONVERSATIONS = 200
_PRIVATE_TAG = re.compile(r"<(?P<close>/)?(?P<name>think|analysis|reasoning)\b[^>]*>", re.I)


def _public_text(text: str) -> str:
    parts: list[str] = []
    stack: list[str] = []
    previous = 0
    for match in _PRIVATE_TAG.finditer(text):
        if not stack:
            parts.append(text[previous : match.start()])
        name = match.group("name").lower()
        if match.group("close"):
            if stack and stack[-1] == name:
                stack.pop()
        elif not match.group(0).endswith("/>"):
            stack.append(name)
        previous = match.end()
    if not stack:
        parts.append(text[previous:])
    return "".join(parts)


def public_snapshot(answer: ChatAnswer) -> ChatAnswer:
    """Persist only declared public fields, with reasoning tags removed defensively."""

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return _public_text(value)[:32000]
        if isinstance(value, list):
            return [clean(v) for v in value[:100]]
        if isinstance(value, dict):
            return {k: clean(v) for k, v in list(value.items())[:100]}
        return value

    data = answer.model_dump(mode="json")
    data["answer"] = clean(data["answer"])
    data["citations"] = clean(data["citations"])
    data["tool_trace"] = clean(data["tool_trace"][:12])
    schemas: dict[str, type[BaseModel]] = {
        "search_documents": SearchArgs,
        "search_norms": SearchArgs,
        "get_document_metadata": DocumentIdArgs,
        "get_extracted_fields": DocumentIdArgs,
        "retrieve_source_evidence": EvidenceArgs,
        "calculate_boq_line": BoqLineArgs,
        "list_findings": ListFindingsArgs,
    }
    for entry in data["tool_trace"]:
        schema = schemas.get(entry["tool"])
        try:
            if schema is None:
                entry["args"] = {}
            else:
                # Invalid calls can contain arbitrary extra/private keys or wrong types.
                # Preserve only arguments that passed the same schema as tool execution.
                schema.model_validate(entry["args"])
        except ValidationError:
            entry["args"] = {}
        entry["result_summary"] = entry["result_summary"][:6000]
    data["model"] = clean(data["model"])[:256]
    data["warnings"] = [clean(warning)[:500] for warning in data["warnings"][:100]]
    if len(json.dumps(data, ensure_ascii=False).encode()) > 200_000:
        data["answer"] = data["answer"][:8000]
        data["citations"] = data["citations"][:20]
        for citation in data["citations"]:
            for key, value in citation.items():
                if isinstance(value, str):
                    citation[key] = value[:200]
        for entry in data["tool_trace"]:
            entry["args"] = {}
            entry["result_summary"] = entry["result_summary"][:500]
        data["warnings"] = [warning[:200] for warning in data["warnings"][:20]]
        data["warnings"].append("public_snapshot_truncated")
    return ChatAnswer.model_validate(data)


@dataclass(frozen=True)
class Claim:
    conversation_id: str
    internal_id: uuid.UUID
    request_id: uuid.UUID
    terminal: dict[str, Any] | None = None
    terminal_kind: str | None = None


def conversation_or_404(db: Session, project_id: uuid.UUID, public_id: str) -> ChatConversation:
    row = db.scalar(select(ChatConversation).where(ChatConversation.public_id == public_id))
    if row is None or row.project_id != project_id:
        raise ApiProblem(404, "conversation-not-found", "Conversation not found")
    return row


def claim_turn(
    db: Session,
    project_id: uuid.UUID,
    public_id: str | None,
    request_id: uuid.UUID | None,
    message: str,
) -> Claim:
    # Project lock serializes creation/quota checks; release before any provider I/O.
    if db.scalar(select(Project.id).where(Project.id == project_id).with_for_update()) is None:
        raise ApiProblem(404, "not-found", "Project not found")
    public_id = public_id or str(uuid.uuid4())
    request_id = request_id or uuid.uuid4()
    row = db.scalar(select(ChatConversation).where(ChatConversation.public_id == public_id))
    if row is not None and row.project_id != project_id:
        raise ApiProblem(404, "conversation-not-found", "Conversation not found")
    if row is None:
        count = (
            db.scalar(
                select(func.count())
                .select_from(ChatConversation)
                .where(ChatConversation.project_id == project_id)
            )
            or 0
        )
        if count >= MAX_CONVERSATIONS:
            raise ApiProblem(429, "chat-history-full", "Project conversation limit reached")
        row = ChatConversation(project_id=project_id, public_id=public_id)
        db.add(row)
        try:
            db.flush()
        except IntegrityError as exc:  # another project may have claimed the same opaque id
            db.rollback()
            raise ApiProblem(
                409, "conversation-conflict", "Conversation id already claimed"
            ) from exc
    prior = db.scalar(
        select(ChatMessage).where(
            ChatMessage.conversation_id == row.id,
            ChatMessage.request_id == request_id,
            ChatMessage.kind == "user",
        )
    )
    if prior is not None:
        if prior.text != message:
            raise ApiProblem(
                409, "chat-request-conflict", "Request id was used for another message"
            )
        terminal = db.scalar(
            select(ChatMessage).where(
                ChatMessage.conversation_id == row.id,
                ChatMessage.request_id == request_id,
                ChatMessage.kind != "user",
            )
        )
        if terminal is None:
            raise ApiProblem(409, "chat-request-pending", "This turn has no terminal result yet")
        claim = Claim(row.public_id, row.id, request_id, dict(terminal.payload), terminal.kind)
        db.commit()
        return claim
    count = (
        db.scalar(
            select(func.count())
            .select_from(ChatMessage)
            .where(ChatMessage.conversation_id == row.id, ChatMessage.kind == "user")
        )
        or 0
    )
    if count >= MAX_TURNS:
        raise ApiProblem(
            429, "chat-history-full", "Conversation limit reached; start a new conversation"
        )
    db.add(
        ChatMessage(
            conversation_id=row.id, request_id=request_id, kind="user", text=message, payload={}
        )
    )
    claim = Claim(row.public_id, row.id, request_id)
    db.commit()
    return claim


def append_terminal(
    sf: sessionmaker[Session], claim: Claim, kind: str, payload: dict[str, Any]
) -> None:
    with sf.begin() as db:
        db.add(
            ChatMessage(
                conversation_id=claim.internal_id,
                request_id=claim.request_id,
                kind=kind,
                payload=payload,
            )
        )
