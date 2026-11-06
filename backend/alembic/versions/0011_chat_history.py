"""Append-only project chat history.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_conversation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("public_id", sa.String(64), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_chat_conversation"),
        sa.UniqueConstraint("public_id", name="uq_chat_conversation_public_id"),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name="fk_chat_conversation_project_id_project"
        ),
    )
    op.create_index("ix_chat_conversation_project_id_id", "chat_conversation", ["project_id", "id"])
    op.create_table(
        "chat_message",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_chat_message"),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["chat_conversation.id"],
            name="fk_chat_message_conversation_id_chat_conversation",
        ),
        sa.UniqueConstraint(
            "conversation_id",
            "request_id",
            "kind",
            name="uq_chat_message_conversation_id_request_id_kind",
        ),
        sa.CheckConstraint("kind IN ('user', 'assistant', 'error')", name="ck_chat_message_kind"),
        sa.CheckConstraint(
            "octet_length(payload::text) <= 262144", name="ck_chat_message_payload_size"
        ),
    )
    op.create_index("ix_chat_message_conversation_id_id", "chat_message", ["conversation_id", "id"])
    op.create_index(
        "uq_chat_message_terminal",
        "chat_message",
        ["conversation_id", "request_id"],
        unique=True,
        postgresql_where=sa.text("kind <> 'user'"),
    )
    op.execute("""CREATE FUNCTION protect_chat_message() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'chat messages are append-only'; END $$""")
    op.execute(
        "CREATE TRIGGER chat_message_immutable BEFORE UPDATE OR DELETE ON chat_message "
        "FOR EACH ROW EXECUTE FUNCTION protect_chat_message()"
    )
    op.execute(
        "CREATE TRIGGER chat_message_no_truncate BEFORE TRUNCATE ON chat_message "
        "FOR EACH STATEMENT EXECUTE FUNCTION protect_chat_message()"
    )
    op.execute(
        "CREATE TRIGGER chat_conversation_immutable BEFORE UPDATE OR DELETE ON chat_conversation "
        "FOR EACH ROW EXECUTE FUNCTION protect_chat_message()"
    )
    op.execute(
        "CREATE TRIGGER chat_conversation_no_truncate BEFORE TRUNCATE ON chat_conversation "
        "FOR EACH STATEMENT EXECUTE FUNCTION protect_chat_message()"
    )


def downgrade() -> None:
    op.drop_table("chat_message")
    op.drop_table("chat_conversation")
    op.execute("DROP FUNCTION protect_chat_message()")
