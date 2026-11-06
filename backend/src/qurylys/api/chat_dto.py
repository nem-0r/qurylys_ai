"""Public chat/history transport only; separate from document schemas."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    conversation_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    request_id: uuid.UUID | None = None


class ConversationOut(BaseModel):
    id: str
    created_at: datetime


class ConversationsPage(BaseModel):
    items: list[ConversationOut]
    next_cursor: uuid.UUID | None


class MessageOut(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    kind: Literal["user", "assistant", "error"]
    text: str | None
    payload: dict[str, Any]
    created_at: datetime


class HistoryPage(BaseModel):
    conversation_id: str
    items: list[MessageOut]
    next_cursor: uuid.UUID | None
