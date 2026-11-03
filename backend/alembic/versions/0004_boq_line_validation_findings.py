"""boq_line, validation_run, validation_finding, finding_event, link tables

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('validation_run',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('rules_version', sa.Text(), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('inputs_hash', sa.String(length=64), nullable=True),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('running', 'completed', 'failed')", name=op.f('ck_validation_run_status')),
    sa.ForeignKeyConstraint(['project_id'], ['project.id'], name=op.f('fk_validation_run_project_id_project'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_validation_run'))
    )
    op.create_index('ix_validation_run_project_id_created_at', 'validation_run', ['project_id', sa.literal_column('created_at DESC')], unique=False)
    op.create_table('validation_finding',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('validation_run_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=True),
    sa.Column('category', sa.Text(), nullable=False),
    sa.Column('severity', sa.Text(), nullable=False),
    sa.Column('rule_id', sa.Text(), nullable=False),
    sa.Column('subject_key', sa.Text(), nullable=False),
    sa.Column('provenance', sa.Text(), server_default='rule', nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.Column('expected', sa.Numeric(precision=24, scale=6), nullable=True),
    sa.Column('actual', sa.Numeric(precision=24, scale=6), nullable=True),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('affected_fields', sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('affected_lines', sa.ARRAY(sa.Integer()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('status', sa.Text(), server_default='open', nullable=False),
    sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('previous_finding_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("category IN ('missing', 'arithmetic_mismatch', 'unsupported_value', 'document_inconsistency', 'requires_review', 'rule_error')", name=op.f('ck_validation_finding_category')),
    sa.CheckConstraint("provenance IN ('rule', 'model')", name=op.f('ck_validation_finding_provenance')),
    sa.CheckConstraint("severity IN ('info', 'warning', 'error')", name=op.f('ck_validation_finding_severity')),
    sa.CheckConstraint("status IN ('open', 'confirmed', 'dismissed', 'resolved_by_correction')", name=op.f('ck_validation_finding_status')),
    sa.ForeignKeyConstraint(['document_id'], ['document.id'], name=op.f('fk_validation_finding_document_id_document'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['previous_finding_id'], ['validation_finding.id'], name=op.f('fk_validation_finding_previous_finding_id_validation_finding'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['project.id'], name=op.f('fk_validation_finding_project_id_project'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['validation_run_id'], ['validation_run.id'], name=op.f('fk_validation_finding_validation_run_id_validation_run'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_validation_finding')),
    sa.UniqueConstraint('validation_run_id', 'subject_key', name='uq_validation_finding_validation_run_id_subject_key')
    )
    op.create_index('ix_validation_finding_project_id_created_at', 'validation_finding', ['project_id', 'created_at'], unique=False)
    op.create_index('ix_validation_finding_validation_run_id_status', 'validation_finding', ['validation_run_id', 'status'], unique=False)
    op.create_table('finding_event',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('finding_id', sa.Uuid(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('event_type', sa.Text(), nullable=False),
    sa.Column('from_status', sa.Text(), nullable=True),
    sa.Column('to_status', sa.Text(), nullable=False),
    sa.Column('actor', sa.Text(), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.CheckConstraint("event_type IN ('created', 'status_changed', 'carried_over', 'auto_resolved', 'comment')", name=op.f('ck_finding_event_event_type')),
    sa.CheckConstraint("from_status IS NULL OR from_status IN ('open', 'confirmed', 'dismissed', 'resolved_by_correction')", name=op.f('ck_finding_event_from_status')),
    sa.CheckConstraint("to_status IN ('open', 'confirmed', 'dismissed', 'resolved_by_correction')", name=op.f('ck_finding_event_to_status')),
    sa.ForeignKeyConstraint(['finding_id'], ['validation_finding.id'], name=op.f('fk_finding_event_finding_id_validation_finding'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_finding_event')),
    sa.UniqueConstraint('finding_id', 'seq', name='uq_finding_event_finding_id_seq')
    )
    op.create_table('boq_line',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('extraction_run_id', sa.Uuid(), nullable=False),
    sa.Column('document_page_id', sa.Uuid(), nullable=False),
    sa.Column('row_index', sa.Integer(), nullable=False),
    sa.Column('row_kind', sa.Text(), server_default='item', nullable=False),
    sa.Column('item_code', sa.Text(), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('unit_raw', sa.Text(), nullable=True),
    sa.Column('unit_normalized', sa.Text(), nullable=True),
    sa.Column('quantity', sa.Numeric(precision=20, scale=6), nullable=True),
    sa.Column('unit_price', sa.Numeric(precision=20, scale=6), nullable=True),
    sa.Column('line_total', sa.Numeric(precision=20, scale=4), nullable=True),
    sa.Column('quantity_raw', sa.Text(), nullable=True),
    sa.Column('unit_price_raw', sa.Text(), nullable=True),
    sa.Column('line_total_raw', sa.Text(), nullable=True),
    sa.Column('section', sa.Text(), nullable=True),
    sa.Column('method', sa.Text(), server_default='rule', nullable=False),
    sa.Column('table_mode', sa.Text(), nullable=False),
    sa.Column('parse_flags', sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('row_bbox', sa.ARRAY(sa.Numeric(precision=10, scale=2)), nullable=False),
    sa.Column('cells', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("method IN ('rule', 'ocr', 'llm', 'vlm')", name=op.f('ck_boq_line_method')),
    sa.CheckConstraint("row_kind IN ('item', 'section', 'subtotal', 'total', 'vat', 'total_with_vat')", name=op.f('ck_boq_line_row_kind')),
    sa.CheckConstraint("table_mode IN ('ruled', 'borderless')", name=op.f('ck_boq_line_table_mode')),
    sa.ForeignKeyConstraint(['document_page_id'], ['document_page.id'], name=op.f('fk_boq_line_document_page_id_document_page')),
    sa.ForeignKeyConstraint(['extraction_run_id'], ['extraction_run.id'], name=op.f('fk_boq_line_extraction_run_id_extraction_run'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_boq_line')),
    sa.UniqueConstraint('extraction_run_id', 'row_index', name='uq_boq_line_extraction_run_id_row_index')
    )
    op.create_table('validation_finding_boq_line',
    sa.Column('finding_id', sa.Uuid(), nullable=False),
    sa.Column('boq_line_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['boq_line_id'], ['boq_line.id'], name=op.f('fk_validation_finding_boq_line_boq_line_id_boq_line'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['finding_id'], ['validation_finding.id'], name=op.f('fk_validation_finding_boq_line_finding_id_validation_finding'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('finding_id', 'boq_line_id', name=op.f('pk_validation_finding_boq_line'))
    )
    op.create_table('validation_finding_field',
    sa.Column('finding_id', sa.Uuid(), nullable=False),
    sa.Column('extracted_field_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['extracted_field_id'], ['extracted_field.id'], name=op.f('fk_validation_finding_field_extracted_field_id_extracted_field'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['finding_id'], ['validation_finding.id'], name=op.f('fk_validation_finding_field_finding_id_validation_finding'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('finding_id', 'extracted_field_id', name=op.f('pk_validation_finding_field'))
    )
    # finding_event is append-only: UPDATE is rejected (DELETE only happens via FK cascade).
    op.execute(
        """
        CREATE FUNCTION finding_event_no_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'finding_event is append-only'
                USING ERRCODE = 'integrity_constraint_violation';
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER trg_finding_event_no_update BEFORE UPDATE ON finding_event "
        "FOR EACH ROW EXECUTE FUNCTION finding_event_no_update()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_finding_event_no_update ON finding_event")
    op.execute("DROP FUNCTION IF EXISTS finding_event_no_update()")
    op.drop_table('validation_finding_field')
    op.drop_table('validation_finding_boq_line')
    op.drop_table('boq_line')
    op.drop_table('finding_event')
    op.drop_index('ix_validation_finding_validation_run_id_status', table_name='validation_finding')
    op.drop_index('ix_validation_finding_project_id_created_at', table_name='validation_finding')
    op.drop_table('validation_finding')
    op.drop_index('ix_validation_run_project_id_created_at', table_name='validation_run')
    op.drop_table('validation_run')
