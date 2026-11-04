"""processing_job.methods column; 'llm' job_stage stage name

Revision ID: 0006
Revises: 0005

Implements .orchestrator/LLMX_DB_FOLLOWUP.md: requested extraction methods live on the job row
(replacing the derived/extraction_methods.json marker file) and the LLM stage persists a
job_stage row.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

_STAGES_OLD = (
    "'inspect', 'detect_language', 'text', 'ocr', 'tables', 'extract', 'validate', "
    "'evidence', 'persist'"
)
_STAGES_NEW = (
    "'inspect', 'detect_language', 'text', 'ocr', 'tables', 'extract', 'llm', 'validate', "
    "'evidence', 'persist'"
)
_METHODS_CK = "ck_processing_job_methods"
_STAGE_CK = "ck_job_stage_stage"


def upgrade() -> None:
    # Existing rows get {rule}: that is what every pre-0006 job ran (the marker file is gone).
    op.add_column(
        "processing_job",
        sa.Column(
            "methods",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("ARRAY['rule']::text[]"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f(_METHODS_CK),
        "processing_job",
        "methods <@ ARRAY['rule', 'llm']::text[] AND cardinality(methods) >= 1",
    )
    op.drop_constraint(op.f(_STAGE_CK), "job_stage", type_="check")
    op.create_check_constraint(op.f(_STAGE_CK), "job_stage", f"stage IN ({_STAGES_NEW})")


def downgrade() -> None:
    op.execute("DELETE FROM job_stage WHERE stage = 'llm'")
    op.drop_constraint(op.f(_STAGE_CK), "job_stage", type_="check")
    op.create_check_constraint(op.f(_STAGE_CK), "job_stage", f"stage IN ({_STAGES_OLD})")
    op.drop_constraint(op.f(_METHODS_CK), "processing_job", type_="check")
    op.drop_column("processing_job", "methods")
