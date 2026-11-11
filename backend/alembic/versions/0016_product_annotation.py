"""Product annotation & evaluation tables (separate from research gold).

Revision ID: 0016
Revises: 0015

annotation_label and annotation_score_run are append-only (trigger rejects UPDATE/DELETE, like
gold_label). Foreign keys carry no ON DELETE CASCADE so labels can never be removed implicitly.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

_TS = dict(server_default=sa.text("clock_timestamp()"), nullable=False)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.create_table(
        "annotation_task",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("schema", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("guideline_version", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="open", nullable=False),
        sa.Column("boq_sample_pages", sa.Integer(), server_default="2", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), **_TS),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_annotation_task_project_id_project")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_annotation_task")),
        sa.CheckConstraint(
            _in("schema", ("contract_v1", "boq_v1")), name=op.f("ck_annotation_task_schema")
        ),
        sa.CheckConstraint(
            _in("mode", ("blind", "assisted")), name=op.f("ck_annotation_task_mode")
        ),
        sa.CheckConstraint(
            _in("status", ("open", "closed")), name=op.f("ck_annotation_task_status")
        ),
        sa.CheckConstraint(
            "boq_sample_pages BETWEEN 1 AND 20", name=op.f("ck_annotation_task_boq_sample_pages")
        ),
    )
    op.create_index(
        "ix_annotation_task_project_id_created_at", "annotation_task", ["project_id", "created_at"]
    )

    op.create_table(
        "annotation_task_document",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("sampled_pages", postgresql.ARRAY(sa.Integer()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), **_TS),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["annotation_task.id"],
            name=op.f("fk_annotation_task_document_task_id_annotation_task"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["document.id"],
            name=op.f("fk_annotation_task_document_document_id_document"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_annotation_task_document")),
        sa.UniqueConstraint("task_id", "document_id", name="uq_annotation_task_document_task_doc"),
    )
    op.create_index(
        "ix_annotation_task_document_document_id", "annotation_task_document", ["document_id"]
    )

    op.create_table(
        "annotation_assignment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("annotator", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), **_TS),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["annotation_task.id"],
            name=op.f("fk_annotation_assignment_task_id_annotation_task"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["document.id"],
            name=op.f("fk_annotation_assignment_document_id_document"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_annotation_assignment")),
        sa.CheckConstraint(_in("role", ("A", "B")), name=op.f("ck_annotation_assignment_role")),
        sa.CheckConstraint(
            "btrim(annotator) <> ''", name=op.f("ck_annotation_assignment_annotator_nonblank")
        ),
        sa.UniqueConstraint("task_id", "document_id", "role", name="uq_annotation_assignment_role"),
        sa.UniqueConstraint(
            "task_id", "document_id", "annotator", name="uq_annotation_assignment_annotator"
        ),
    )
    op.create_index(
        "ix_annotation_assignment_task_id_document_id",
        "annotation_assignment",
        ["task_id", "document_id"],
    )

    op.create_table(
        "annotation_label",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("annotator", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("field_name", sa.Text(), nullable=False),
        sa.Column("line_key", sa.Text(), server_default="", nullable=False),
        sa.Column("flag", sa.Text(), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=True),
        sa.Column("canonical_value", sa.Text(), nullable=True),
        sa.Column("evidence_page_no", sa.Integer(), nullable=True),
        sa.Column("evidence_bbox", postgresql.ARRAY(sa.Float()), nullable=True),
        sa.Column("evidence_text", sa.Text(), nullable=True),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("guideline_version", sa.Text(), nullable=False),
        sa.Column("normalization_version", sa.String(length=32), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("submitted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), **_TS),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["annotation_task.id"],
            name=op.f("fk_annotation_label_task_id_annotation_task"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["document.id"], name=op.f("fk_annotation_label_document_id_document")
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["annotation_label.id"],
            name=op.f("fk_annotation_label_supersedes_id_annotation_label"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_annotation_label")),
        sa.UniqueConstraint("seq", name=op.f("uq_annotation_label_seq")),
        sa.CheckConstraint(
            _in("role", ("A", "B", "adjudicator")), name=op.f("ck_annotation_label_role")
        ),
        sa.CheckConstraint(
            _in("flag", ("value", "not_present", "ambiguous")),
            name=op.f("ck_annotation_label_flag"),
        ),
        sa.CheckConstraint(
            _in("mode", ("blind", "assisted")), name=op.f("ck_annotation_label_mode")
        ),
        sa.CheckConstraint(
            "role <> 'adjudicator' OR (rationale IS NOT NULL AND btrim(rationale) <> '')",
            name=op.f("ck_annotation_label_adjudicator_rationale"),
        ),
        sa.CheckConstraint(
            "flag <> 'value' OR (raw_value IS NOT NULL AND canonical_value IS NOT NULL)",
            name=op.f("ck_annotation_label_value_present"),
        ),
        sa.CheckConstraint(
            "evidence_page_no IS NULL OR evidence_page_no >= 1",
            name=op.f("ck_annotation_label_evidence_page"),
        ),
    )
    op.create_index(
        "ix_annotation_label_task_id_document_id", "annotation_label", ["task_id", "document_id"]
    )
    op.create_index("ix_annotation_label_document_id", "annotation_label", ["document_id"])

    op.create_table(
        "annotation_score_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("method_filter", sa.Text(), nullable=True),
        sa.Column("run_ids", postgresql.JSONB(), nullable=False),
        sa.Column("normalization_version", sa.String(length=32), nullable=False),
        sa.Column("normalization_sha256", sa.String(length=64), nullable=False),
        sa.Column("matching_version", sa.String(length=32), nullable=False),
        sa.Column("gold_complete", sa.Boolean(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), **_TS),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["annotation_task.id"],
            name=op.f("fk_annotation_score_run_task_id_annotation_task"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_annotation_score_run")),
        sa.CheckConstraint(
            _in("mode", ("blind", "assisted")), name=op.f("ck_annotation_score_run_mode")
        ),
    )
    op.create_index(
        "ix_annotation_score_run_task_id_created_at",
        "annotation_score_run",
        ["task_id", "created_at"],
    )

    op.execute(
        """
        CREATE FUNCTION annotation_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME
                USING ERRCODE = 'integrity_constraint_violation';
        END $$
        """
    )
    for table in ("annotation_label", "annotation_score_run"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION annotation_append_only()"
        )


def downgrade() -> None:
    for table in ("annotation_score_run", "annotation_label"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS annotation_append_only()")
    op.drop_table("annotation_score_run")
    op.drop_table("annotation_label")
    op.drop_table("annotation_assignment")
    op.drop_table("annotation_task_document")
    op.drop_table("annotation_task")
