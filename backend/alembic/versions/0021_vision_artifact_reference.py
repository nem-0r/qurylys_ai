"""Append-only trusted vision artifact references, not extraction publication.

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vision_artifact_reference",
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("generation_id", sa.Uuid(), nullable=False),
        sa.Column("original_sha256", sa.String(64), nullable=False),
        sa.Column("binding_sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("attempt_id"),
        sa.ForeignKeyConstraint(["attempt_id"], ["vision_invocation_claim.id"]),
        sa.ForeignKeyConstraint(["attempt_id"], ["llm_call_ledger.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"]),
        sa.UniqueConstraint("storage_key"),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 16777216", name="size"),
    )
    op.execute("""CREATE FUNCTION vision_reference_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'vision artifact reference is append-only'; END; $$""")
    op.execute("""CREATE TRIGGER vision_reference_no_mutation BEFORE UPDATE OR DELETE
        ON vision_artifact_reference FOR EACH ROW EXECUTE FUNCTION vision_reference_immutable()""")
    op.execute("""CREATE TRIGGER vision_reference_no_truncate BEFORE TRUNCATE
        ON vision_artifact_reference FOR EACH STATEMENT EXECUTE FUNCTION vision_reference_immutable()""")


def downgrade() -> None:
    op.drop_table("vision_artifact_reference")
    op.execute("DROP FUNCTION vision_reference_immutable()")
