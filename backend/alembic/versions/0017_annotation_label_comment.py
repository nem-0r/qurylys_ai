"""Optional annotator comment on annotation labels.

Revision ID: 0017
Revises: 0016

Adds a nullable column only. The append-only trigger fires on row UPDATE/DELETE, not on DDL, so
it stays in force (existing rows keep comment NULL without being rewritten).
"""

import sqlalchemy as sa

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("annotation_label", sa.Column("comment", sa.Text(), nullable=True))


def downgrade() -> None:
    # Drops the comments (data loss by design); labels themselves are untouched.
    op.drop_column("annotation_label", "comment")
