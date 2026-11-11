"""extracted_field.flags: review flags produced by extraction.

Revision ID: 0019
Revises: 0018

Nullable text[] with server default '{}' (existing rows read as no flags). The column is written
once together with the row; extracted_field predictions stay immutable and corrections stay in
field_review (append-only). No other table is touched.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "extracted_field",
        sa.Column(
            "flags",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("extracted_field", "flags")
