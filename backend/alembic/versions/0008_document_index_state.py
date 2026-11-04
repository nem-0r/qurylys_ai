"""document vector-index state (project_docs indexing)

Revision ID: 0008
Revises: 0007

document.index_status: not_indexed | pending | indexed | failed. index_version / indexed_run_id
/ indexed_chunk_count / indexed_at describe what is currently in Qdrant for the document, so the
UI and the assistant can tell "not indexed yet" from "no match".
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "document",
        sa.Column("index_status", sa.Text(), server_default="not_indexed", nullable=False),
    )
    op.add_column("document", sa.Column("index_version", sa.Text(), nullable=True))
    op.add_column("document", sa.Column("indexed_run_id", sa.Uuid(), nullable=True))
    op.add_column("document", sa.Column("indexed_chunk_count", sa.Integer(), nullable=True))
    op.add_column("document", sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("document", sa.Column("index_error", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_document_index_status"),
        "document",
        "index_status IN ('not_indexed', 'pending', 'indexed', 'failed')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_document_index_status"), "document", type_="check")
    for col in (
        "index_error",
        "indexed_at",
        "indexed_chunk_count",
        "indexed_run_id",
        "index_version",
        "index_status",
    ):
        op.drop_column("document", col)
