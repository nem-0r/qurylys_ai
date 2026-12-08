"""Append-only historical vision candidate admission, not product publication.

Revision ID: 0022
Revises: 0021
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vision_candidate_acceptance",
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("generation_id", sa.Uuid(), nullable=False),
        sa.Column("original_sha256", sa.String(64), nullable=False),
        sa.Column("binding_sha256", sa.String(64), nullable=False),
        sa.Column("validation_version", sa.Text(), nullable=False),
        sa.Column("field_names", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("attempt_id"),
        sa.ForeignKeyConstraint(["attempt_id"], ["vision_artifact_reference.attempt_id"]),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"]),
        sa.ForeignKeyConstraint(["document_id"], ["document.id"]),
        sa.ForeignKeyConstraint(["generation_id"], ["extraction_run.id"]),
    )
    op.execute("""CREATE FUNCTION vision_acceptance_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'vision candidate acceptance is append-only'; END; $$""")
    op.execute("""CREATE TRIGGER vision_acceptance_no_mutation BEFORE UPDATE OR DELETE
        ON vision_candidate_acceptance FOR EACH ROW EXECUTE FUNCTION vision_acceptance_immutable()""")
    op.execute("""CREATE TRIGGER vision_acceptance_no_truncate BEFORE TRUNCATE
        ON vision_candidate_acceptance FOR EACH STATEMENT EXECUTE FUNCTION vision_acceptance_immutable()""")


def downgrade() -> None:
    op.drop_table("vision_candidate_acceptance")
    op.execute("DROP FUNCTION vision_acceptance_immutable()")
