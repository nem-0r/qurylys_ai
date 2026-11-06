"""Project-scoped conversations and immutable public chat events (BP-07)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from qurylys.db.ids import new_id
from qurylys.db.session import Base


class ChatConversation(Base):
    __tablename__ = "chat_conversation"
    __table_args__ = (Index("ix_chat_conversation_project_id_id", "project_id", "id"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    public_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ChatMessage(Base):
    __tablename__ = "chat_message"
    __table_args__ = (
        CheckConstraint("kind IN ('user', 'assistant', 'error')", name="kind"),
        CheckConstraint("octet_length(payload::text) <= 262144", name="payload_size"),
        UniqueConstraint("conversation_id", "request_id", "kind"),
        Index(
            "uq_chat_message_terminal",
            "conversation_id",
            "request_id",
            unique=True,
            postgresql_where=sql_text("kind <> 'user'"),
        ),
        Index("ix_chat_message_conversation_id_id", "conversation_id", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_conversation.id"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
