"""Bound reconciler publications with durable, ephemeral dispatch leases.

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "task_dispatch_lease",
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('index', 'research')", name=op.f("ck_task_dispatch_lease_kind")
        ),
        sa.PrimaryKeyConstraint("kind", "target_id", name="pk_task_dispatch_lease"),
    )
    op.create_index("ix_task_dispatch_lease_expires_at", "task_dispatch_lease", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_task_dispatch_lease_expires_at", table_name="task_dispatch_lease")
    op.drop_table("task_dispatch_lease")
