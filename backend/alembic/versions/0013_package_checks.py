"""Immutable user-defined package checks.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "package_template",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("package_template.id")),
        sa.Column("source", sa.Text()),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("project_id", "name", "version", name="uq_package_template_version"),
        sa.CheckConstraint("version > 0", name="ck_package_template_version"),
    )
    op.create_index("ix_package_template_project", "package_template", ["project_id"])
    op.create_table(
        "package_run",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id"), nullable=False),
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("package_template.id")),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("classifier_version", sa.Text(), nullable=False),
        sa.Column("report", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('completed','partial','failed')", name="ck_package_run_status"
        ),
    )
    op.create_index("ix_package_run_project", "package_run", ["project_id", "created_at", "id"])
    op.create_table(
        "package_decision",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("package_run.id"), nullable=False),
        sa.Column("row_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("classification", sa.Text()),
        sa.Column("comment", sa.Text()),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("run_id", "row_id", "seq", name="uq_package_decision_seq"),
        sa.CheckConstraint("seq > 0", name="ck_package_decision_seq"),
        sa.CheckConstraint(
            "action IN ('confirm','reclassify','dismiss')", name="ck_package_decision_action"
        ),
    )
    op.execute("""CREATE FUNCTION package_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'package records are append-only'; END; $$""")
    for table in ("package_template", "package_run", "package_decision"):
        op.execute(
            f"CREATE TRIGGER {table}_no_mutation BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION package_immutable()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION package_immutable()"
        )


def downgrade() -> None:
    for table in ("package_decision", "package_run", "package_template"):
        op.drop_table(table)
    op.execute("DROP FUNCTION package_immutable()")
