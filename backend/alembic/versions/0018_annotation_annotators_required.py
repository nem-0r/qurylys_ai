"""Annotation task setting annotators_required (1 = single annotator, 2 = A and B).

Revision ID: 0018
Revises: 0017

Adds a NOT NULL column with server default 2 (existing tasks keep the two-annotator protocol)
and a CHECK in (1, 2). Labels are untouched; the append-only trigger is not involved.
"""

import sqlalchemy as sa

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "annotation_task",
        sa.Column("annotators_required", sa.Integer(), server_default="2", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_annotation_task_annotators_required"),
        "annotation_task",
        "annotators_required IN (1, 2)",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_annotation_task_annotators_required"), "annotation_task", type_="check"
    )
    op.drop_column("annotation_task", "annotators_required")
