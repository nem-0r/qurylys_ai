"""Append-only content-free project audit ledger.

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_event",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id"), nullable=False),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("document.id")),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("processing_job.id")),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(16), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("dedupe_key", sa.String(128), unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("actor = 'local'", name=op.f("ck_audit_event_actor")),
    )
    op.create_index(
        "ix_audit_event_project_created", "audit_event", ["project_id", "created_at", "id"]
    )
    op.execute("""CREATE FUNCTION audit_event_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'audit_event is append-only'; END; $$""")
    op.execute("""CREATE TRIGGER audit_event_no_mutation BEFORE UPDATE OR DELETE ON audit_event
                  FOR EACH ROW EXECUTE FUNCTION audit_event_immutable()""")
    op.execute("""CREATE TRIGGER audit_event_no_truncate BEFORE TRUNCATE ON audit_event
                  FOR EACH STATEMENT EXECUTE FUNCTION audit_event_immutable()""")


def downgrade() -> None:
    op.drop_table("audit_event")
    op.execute("DROP FUNCTION audit_event_immutable()")
