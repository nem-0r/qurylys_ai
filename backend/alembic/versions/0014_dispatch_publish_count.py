"""Count reconciler publications per dispatch lease so republishing is capped.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "task_dispatch_lease",
        sa.Column("publish_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("task_dispatch_lease", "publish_count")
