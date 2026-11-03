"""allow value_type 'deadline'; one active job per document

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_OLD = "value_type IN ('string', 'date', 'decimal', 'party', 'currency')"
_NEW = "value_type IN ('string', 'date', 'decimal', 'party', 'currency', 'deadline')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_extracted_field_value_type"), "extracted_field", type_="check")
    op.create_check_constraint(op.f("ck_extracted_field_value_type"), "extracted_field", _NEW)
    op.create_index(
        "uq_processing_job_active_document",
        "processing_job",
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('PENDING', 'QUEUED', 'PROCESSING', 'RETRYING')"),
    )


def downgrade() -> None:
    op.drop_index("uq_processing_job_active_document", table_name="processing_job")
    op.drop_constraint(op.f("ck_extracted_field_value_type"), "extracted_field", type_="check")
    op.create_check_constraint(op.f("ck_extracted_field_value_type"), "extracted_field", _OLD)
