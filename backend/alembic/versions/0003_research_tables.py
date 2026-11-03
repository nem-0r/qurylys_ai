"""research tables

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


_TRIGGERS_SQL = [
    # --- append-only tables -------------------------------------------------------------
    """
    CREATE FUNCTION research_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION '% is append-only', TG_TABLE_NAME
            USING ERRCODE = 'integrity_constraint_violation';
    END $$
    """,
    """CREATE TRIGGER trg_gold_label_append_only BEFORE UPDATE OR DELETE ON gold_label
       FOR EACH ROW EXECUTE FUNCTION research_append_only()""",
    """CREATE TRIGGER trg_llm_call_ledger_append_only BEFORE UPDATE OR DELETE ON llm_call_ledger
       FOR EACH ROW EXECUTE FUNCTION research_append_only()""",
    # --- frozen dataset: children reject INSERT/UPDATE/DELETE, dataset rejects UPDATE/DELETE ---
    """
    CREATE FUNCTION research_dataset_child_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
        rec record;
        ds uuid;
        frozen timestamptz;
    BEGIN
        IF TG_OP = 'DELETE' THEN rec := OLD; ELSE rec := NEW; END IF;
        IF TG_TABLE_NAME = 'research_sample' THEN
            ds := rec.dataset_id;
        ELSE
            SELECT dataset_id INTO ds FROM research_sample WHERE id = rec.sample_id;
        END IF;
        SELECT frozen_at INTO frozen FROM research_dataset WHERE id = ds;
        IF frozen IS NOT NULL THEN
            RAISE EXCEPTION 'dataset % is frozen: % on % rejected', ds, TG_OP, TG_TABLE_NAME
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN rec;
    END $$
    """,
    *[
        f"""CREATE TRIGGER trg_{t}_dataset_frozen BEFORE INSERT OR UPDATE OR DELETE ON {t}
            FOR EACH ROW EXECUTE FUNCTION research_dataset_child_guard()"""
        for t in ("research_sample", "sample_variant", "gold_line", "gold_label")
    ],
    """
    CREATE FUNCTION research_dataset_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.frozen_at IS NOT NULL THEN
            RAISE EXCEPTION 'dataset % is frozen', OLD.id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END $$
    """,
    """CREATE TRIGGER trg_research_dataset_frozen BEFORE UPDATE OR DELETE ON research_dataset
       FOR EACH ROW EXECUTE FUNCTION research_dataset_guard()""",
    # --- frozen config: only frozen -> superseded status change is allowed -------------------
    """
    CREATE FUNCTION experiment_config_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.frozen_at IS NOT NULL THEN
            IF TG_OP = 'UPDATE' AND NEW.status = 'superseded'
               AND (to_jsonb(NEW) - 'status') = (to_jsonb(OLD) - 'status') THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'experiment_config % is frozen', OLD.id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END $$
    """,
    """CREATE TRIGGER trg_experiment_config_frozen BEFORE UPDATE OR DELETE ON experiment_config
       FOR EACH ROW EXECUTE FUNCTION experiment_config_guard()""",
    # --- experiment_run: kind/dataset/config consistency, identity immutable, never deleted ---
    """
    CREATE FUNCTION experiment_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
        cfg_status text;
        ds_kind text;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'experiment_run rows are never deleted'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.config_id <> OLD.config_id OR NEW.dataset_id <> OLD.dataset_id
               OR NEW.kind <> OLD.kind THEN
                RAISE EXCEPTION 'experiment_run config/dataset/kind are immutable'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END IF;
        SELECT status INTO cfg_status FROM experiment_config WHERE id = NEW.config_id;
        SELECT kind INTO ds_kind FROM research_dataset WHERE id = NEW.dataset_id;
        IF NEW.kind = 'final' AND cfg_status <> 'frozen' THEN
            RAISE EXCEPTION 'final run requires a frozen config'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF NEW.kind = 'pilot' AND ds_kind NOT IN ('pilot', 'synthetic') THEN
            RAISE EXCEPTION 'pilot run requires a pilot dataset'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF NEW.kind = 'final' AND ds_kind NOT IN ('final', 'synthetic') THEN
            RAISE EXCEPTION 'final run requires a final dataset'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END $$
    """,
    """CREATE TRIGGER trg_experiment_run_guard BEFORE INSERT OR UPDATE OR DELETE ON experiment_run
       FOR EACH ROW EXECUTE FUNCTION experiment_run_guard()""",
    # --- model_call: terminal rows are immutable, rows are never deleted ---------------------
    """
    CREATE FUNCTION model_call_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'model_call rows are never deleted'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF OLD.status = 'terminal' THEN
            RAISE EXCEPTION 'model_call % is terminal and immutable', OLD.id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END $$
    """,
    """CREATE TRIGGER trg_model_call_guard BEFORE UPDATE OR DELETE ON model_call
       FOR EACH ROW EXECUTE FUNCTION model_call_guard()""",
]

_DROP_SQL = [
    "DROP TRIGGER IF EXISTS trg_model_call_guard ON model_call",
    "DROP FUNCTION IF EXISTS model_call_guard()",
    "DROP TRIGGER IF EXISTS trg_experiment_run_guard ON experiment_run",
    "DROP FUNCTION IF EXISTS experiment_run_guard()",
    "DROP TRIGGER IF EXISTS trg_experiment_config_frozen ON experiment_config",
    "DROP FUNCTION IF EXISTS experiment_config_guard()",
    "DROP TRIGGER IF EXISTS trg_research_dataset_frozen ON research_dataset",
    "DROP FUNCTION IF EXISTS research_dataset_guard()",
    *[
        f"DROP TRIGGER IF EXISTS trg_{t}_dataset_frozen ON {t}"
        for t in ("research_sample", "sample_variant", "gold_line", "gold_label")
    ],
    "DROP FUNCTION IF EXISTS research_dataset_child_guard()",
    "DROP TRIGGER IF EXISTS trg_llm_call_ledger_append_only ON llm_call_ledger",
    "DROP TRIGGER IF EXISTS trg_gold_label_append_only ON gold_label",
    "DROP FUNCTION IF EXISTS research_append_only()",
]


def _create_triggers() -> None:
    for stmt in _TRIGGERS_SQL:
        op.execute(stmt)


def _drop_triggers() -> None:
    for stmt in _DROP_SQL:
        op.execute(stmt)


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('glossary',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('frozen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_glossary')),
    sa.UniqueConstraint('name', 'version', name='uq_glossary_name_version')
    )
    op.create_table('experiment_config',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('path', sa.Text(), server_default='A', nullable=False),
    sa.Column('derived_from_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.Text(), server_default='draft', nullable=False),
    sa.Column('provider', sa.Text(), nullable=False),
    sa.Column('model_id', sa.Text(), nullable=False),
    sa.Column('model_version', sa.Text(), nullable=True),
    sa.Column('model_digest', sa.Text(), nullable=True),
    sa.Column('is_hosted', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('hosted_opt_in', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('prompt_version', sa.Text(), nullable=False),
    sa.Column('prompt_template_text', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('prompt_sha256', sa.String(length=64), nullable=True),
    sa.Column('output_schema', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('schema_sha256', sa.String(length=64), nullable=True),
    sa.Column('glossary_id', sa.Uuid(), nullable=True),
    sa.Column('normalization_sha256', sa.String(length=64), nullable=True),
    sa.Column('scoring_sha256', sa.String(length=64), nullable=True),
    sa.Column('analysis_plan_sha256', sa.String(length=64), nullable=True),
    sa.Column('call_order_seed', sa.BigInteger(), nullable=False),
    sa.Column('model_seed', sa.BigInteger(), nullable=False),
    sa.Column('bootstrap_seed', sa.BigInteger(), nullable=False),
    sa.Column('bootstrap_resamples', sa.Integer(), server_default='2000', nullable=False),
    sa.Column('repetitions', sa.Integer(), server_default='3', nullable=False),
    sa.Column('budget_cap_usd', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('software_versions', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('freeze_manifest', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('freeze_sha256', sa.String(length=64), nullable=True),
    sa.Column('frozen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('frozen_by', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("path IN ('A', 'B')", name=op.f('ck_experiment_config_path')),
    sa.CheckConstraint("status IN ('draft', 'frozen', 'superseded')", name=op.f('ck_experiment_config_status')),
    sa.CheckConstraint('repetitions >= 1', name=op.f('ck_experiment_config_repetitions')),
    sa.ForeignKeyConstraint(['derived_from_id'], ['experiment_config.id'], name=op.f('fk_experiment_config_derived_from_id_experiment_config')),
    sa.ForeignKeyConstraint(['glossary_id'], ['glossary.id'], name=op.f('fk_experiment_config_glossary_id_glossary')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_experiment_config')),
    sa.UniqueConstraint('name', 'prompt_version', 'model_id', name='uq_experiment_config_name_prompt_model')
    )
    op.create_table('glossary_term',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('glossary_id', sa.Uuid(), nullable=False),
    sa.Column('concept_key', sa.Text(), nullable=False),
    sa.Column('language', sa.Text(), nullable=False),
    sa.Column('standard_form', sa.Text(), nullable=False),
    sa.Column('variant_form', sa.Text(), nullable=False),
    sa.Column('field_scope', sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('category', sa.Text(), nullable=False),
    sa.Column('attestation', sa.Text(), nullable=False),
    sa.Column('valid_a', sa.Boolean(), nullable=True),
    sa.Column('valid_b', sa.Boolean(), nullable=True),
    sa.Column('status', sa.Text(), server_default='candidate', nullable=False),
    sa.CheckConstraint("category IN ('role_label', 'document_label', 'field_label', 'boq_header', 'unit')", name=op.f('ck_glossary_term_category')),
    sa.CheckConstraint("language IN ('ru', 'kk')", name=op.f('ck_glossary_term_language')),
    sa.CheckConstraint("status IN ('candidate', 'accepted', 'rejected')", name=op.f('ck_glossary_term_status')),
    sa.ForeignKeyConstraint(['glossary_id'], ['glossary.id'], name=op.f('fk_glossary_term_glossary_id_glossary'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_glossary_term')),
    sa.UniqueConstraint('glossary_id', 'concept_key', 'language', name='uq_glossary_term_concept_language')
    )
    op.create_table('research_dataset',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('hosted_use_permitted', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('glossary_id', sa.Uuid(), nullable=True),
    sa.Column('frozen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('content_hash', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('pilot', 'final', 'synthetic')", name=op.f('ck_research_dataset_kind')),
    sa.ForeignKeyConstraint(['glossary_id'], ['glossary.id'], name=op.f('fk_research_dataset_glossary_id_glossary')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_research_dataset')),
    sa.UniqueConstraint('name', 'version', name='uq_research_dataset_name_version')
    )
    op.create_table('experiment_run',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('config_id', sa.Uuid(), nullable=False),
    sa.Column('dataset_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='planned', nullable=False),
    sa.Column('failure_reason', sa.Text(), nullable=True),
    sa.Column('planned_calls', sa.Integer(), server_default='0', nullable=False),
    sa.Column('terminal_calls', sa.Integer(), server_default='0', nullable=False),
    sa.Column('model_failed_calls', sa.Integer(), server_default='0', nullable=False),
    sa.Column('infra_failed_calls', sa.Integer(), server_default='0', nullable=False),
    sa.Column('cost_usd', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('pilot', 'final')", name=op.f('ck_experiment_run_kind')),
    sa.CheckConstraint("status IN ('planned', 'in_progress', 'paused', 'completed', 'incomplete', 'failed', 'cancelled')", name=op.f('ck_experiment_run_status')),
    sa.ForeignKeyConstraint(['config_id'], ['experiment_config.id'], name=op.f('fk_experiment_run_config_id_experiment_config')),
    sa.ForeignKeyConstraint(['dataset_id'], ['research_dataset.id'], name=op.f('fk_experiment_run_dataset_id_research_dataset')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_experiment_run'))
    )
    op.create_index('ix_experiment_run_status', 'experiment_run', ['status'], unique=False)
    op.create_index('uq_experiment_run_one_final_per_config', 'experiment_run', ['config_id'], unique=True, postgresql_where=sa.text("kind = 'final' AND status <> 'cancelled'"))
    op.create_table('research_sample',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dataset_id', sa.Uuid(), nullable=False),
    sa.Column('doc_type', sa.Text(), nullable=False),
    sa.Column('origin', sa.Text(), nullable=False),
    sa.Column('source_doc_ref', sa.Text(), nullable=False),
    sa.Column('source_doc_group', sa.Text(), nullable=False),
    sa.Column('provenance_url', sa.Text(), nullable=True),
    sa.Column('source_file_sha256', sa.String(length=64), nullable=True),
    sa.Column('obtained_at', sa.Date(), nullable=True),
    sa.Column('license_note', sa.Text(), nullable=False),
    sa.Column('anonymized_by', sa.Text(), nullable=True),
    sa.Column('anonymization_status', sa.Text(), server_default='pending', nullable=False),
    sa.Column('text_verified_by', sa.Text(), nullable=True),
    sa.Column('text_verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('selection_rank', sa.Integer(), nullable=True),
    sa.Column('status', sa.Text(), server_default='candidate', nullable=False),
    sa.Column('excluded_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("anonymization_status IN ('pending', 'done', 'not_needed')", name=op.f('ck_research_sample_anonymization_status')),
    sa.CheckConstraint("doc_type IN ('contract', 'boq')", name=op.f('ck_research_sample_doc_type')),
    sa.CheckConstraint("origin IN ('public', 'permission_granted', 'synthetic')", name=op.f('ck_research_sample_origin')),
    sa.CheckConstraint("status IN ('candidate', 'provenance_ok', 'text_verified', 'labeled', 'adjudicated', 'locked', 'excluded')", name=op.f('ck_research_sample_status')),
    sa.ForeignKeyConstraint(['dataset_id'], ['research_dataset.id'], name=op.f('fk_research_sample_dataset_id_research_dataset')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_research_sample')),
    sa.UniqueConstraint('dataset_id', 'source_doc_ref', name='uq_research_sample_source_doc_ref')
    )
    op.create_index('ix_research_sample_dataset_id', 'research_sample', ['dataset_id'], unique=False)
    op.create_index('ix_research_sample_source_doc_group', 'research_sample', ['source_doc_group'], unique=False)
    op.create_table('analysis_run',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('experiment_run_id', sa.Uuid(), nullable=False),
    sa.Column('analysis_plan_sha256', sa.String(length=64), nullable=False),
    sa.Column('scoring_version', sa.Text(), nullable=False),
    sa.Column('bootstrap_seed', sa.BigInteger(), nullable=False),
    sa.Column('bootstrap_resamples', sa.Integer(), nullable=False),
    sa.Column('code_commit', sa.Text(), nullable=True),
    sa.Column('variant', sa.Text(), server_default='ALL', nullable=False),
    sa.Column('export_manifest', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("variant IN ('ALL', 'EXCL_INFRA')", name=op.f('ck_analysis_run_variant')),
    sa.ForeignKeyConstraint(['experiment_run_id'], ['experiment_run.id'], name=op.f('fk_analysis_run_experiment_run_id_experiment_run')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analysis_run'))
    )
    op.create_table('gold_line',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('sample_id', sa.Uuid(), nullable=False),
    sa.Column('line_key', sa.Text(), nullable=False),
    sa.Column('row_order', sa.Integer(), nullable=False),
    sa.Column('item_code_canonical', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['sample_id'], ['research_sample.id'], name=op.f('fk_gold_line_sample_id_research_sample')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_gold_line')),
    sa.UniqueConstraint('sample_id', 'line_key', name='uq_gold_line_sample_line_key'),
    sa.UniqueConstraint('sample_id', 'row_order', name='uq_gold_line_sample_row_order')
    )
    op.create_table('sample_variant',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('sample_id', sa.Uuid(), nullable=False),
    sa.Column('condition', sa.Text(), nullable=False),
    sa.Column('language', sa.Text(), nullable=False),
    sa.Column('terminology', sa.Text(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('text_sha256', sa.String(length=64), nullable=False),
    sa.Column('construction_method', sa.Text(), nullable=False),
    sa.Column('substitution_log', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('substitution_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('segment_language_map', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('invariants_passed', sa.Boolean(), nullable=True),
    sa.Column('verified_by', sa.Text(), nullable=True),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("condition IN ('RU_STANDARD', 'RU_VARIANT', 'KZ_STANDARD', 'KZ_VARIANT', 'MIXED_STANDARD', 'MIXED_VARIANT')", name=op.f('ck_sample_variant_condition')),
    sa.CheckConstraint("construction_method IN ('original', 'bilingual_original', 'human_translation', 'mt_postedited', 'glossary_substitution', 'mixed_rule')", name=op.f('ck_sample_variant_construction_method')),
    sa.CheckConstraint("language IN ('ru', 'kk', 'mixed')", name=op.f('ck_sample_variant_language')),
    sa.CheckConstraint("terminology IN ('standard', 'variant')", name=op.f('ck_sample_variant_terminology')),
    sa.ForeignKeyConstraint(['sample_id'], ['research_sample.id'], name=op.f('fk_sample_variant_sample_id_research_sample')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sample_variant')),
    sa.UniqueConstraint('sample_id', 'condition', name='uq_sample_variant_sample_condition')
    )
    op.create_table('gold_label',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('sample_id', sa.Uuid(), nullable=False),
    sa.Column('sample_variant_id', sa.Uuid(), nullable=True),
    sa.Column('supersedes_id', sa.Uuid(), nullable=True),
    sa.Column('field_name', sa.Text(), nullable=False),
    sa.Column('line_key', sa.Text(), server_default='', nullable=False),
    sa.Column('annotator', sa.Text(), nullable=False),
    sa.Column('role', sa.Text(), nullable=False),
    sa.Column('raw_value', sa.Text(), nullable=True),
    sa.Column('canonical_value', sa.Text(), nullable=True),
    sa.Column('accepted_forms', sa.ARRAY(sa.Text()), nullable=True),
    sa.Column('flag', sa.Text(), server_default='value', nullable=False),
    sa.Column('rationale', sa.Text(), nullable=True),
    sa.Column('guideline_version', sa.Text(), nullable=True),
    sa.Column('normalization_sha256', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.CheckConstraint("flag IN ('value', 'not_present', 'ambiguous')", name=op.f('ck_gold_label_flag')),
    sa.CheckConstraint("role <> 'adjudicator' OR rationale IS NOT NULL", name=op.f('ck_gold_label_adjudicator_rationale')),
    sa.CheckConstraint("role IN ('A', 'B', 'adjudicator')", name=op.f('ck_gold_label_role')),
    sa.ForeignKeyConstraint(['sample_id'], ['research_sample.id'], name=op.f('fk_gold_label_sample_id_research_sample')),
    sa.ForeignKeyConstraint(['sample_variant_id'], ['sample_variant.id'], name=op.f('fk_gold_label_sample_variant_id_sample_variant')),
    sa.ForeignKeyConstraint(['supersedes_id'], ['gold_label.id'], name=op.f('fk_gold_label_supersedes_id_gold_label')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_gold_label'))
    )
    op.create_index('ix_gold_label_sample_id', 'gold_label', ['sample_id'], unique=False)
    op.create_table('model_call',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('experiment_run_id', sa.Uuid(), nullable=False),
    sa.Column('sample_variant_id', sa.Uuid(), nullable=False),
    sa.Column('repetition_index', sa.SmallInteger(), nullable=False),
    sa.Column('order_position', sa.Integer(), nullable=False),
    sa.Column('model_seed_used', sa.BigInteger(), nullable=True),
    sa.Column('rendered_prompt_text', sa.Text(), nullable=False),
    sa.Column('rendered_prompt_sha256', sa.String(length=64), nullable=False),
    sa.Column('status', sa.Text(), server_default='pending', nullable=False),
    sa.Column('attempts', sa.SmallInteger(), server_default='0', nullable=False),
    sa.Column('outcome', sa.Text(), nullable=True),
    sa.Column('failure_kind', sa.Text(), nullable=True),
    sa.Column('finish_reason', sa.Text(), nullable=True),
    sa.Column('raw_text', sa.Text(), nullable=True),
    sa.Column('parsed_output', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("failure_kind IS NULL OR failure_kind IN ('none', 'model', 'infra')", name=op.f('ck_model_call_failure_kind')),
    sa.CheckConstraint("outcome IS NULL OR outcome IN ('ok', 'invalid_json', 'schema_error', 'infra_failure')", name=op.f('ck_model_call_outcome')),
    sa.CheckConstraint("status <> 'terminal' OR outcome IS NOT NULL", name=op.f('ck_model_call_terminal_outcome')),
    sa.CheckConstraint("status IN ('pending', 'started', 'terminal')", name=op.f('ck_model_call_status')),
    sa.ForeignKeyConstraint(['experiment_run_id'], ['experiment_run.id'], name=op.f('fk_model_call_experiment_run_id_experiment_run')),
    sa.ForeignKeyConstraint(['sample_variant_id'], ['sample_variant.id'], name=op.f('fk_model_call_sample_variant_id_sample_variant')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_model_call')),
    sa.UniqueConstraint('experiment_run_id', 'order_position', name='uq_model_call_run_order_position'),
    sa.UniqueConstraint('experiment_run_id', 'sample_variant_id', 'repetition_index', name='uq_model_call_run_variant_repetition')
    )
    op.create_index('ix_model_call_run_status', 'model_call', ['experiment_run_id', 'status'], unique=False)
    op.create_table('field_score',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('model_call_id', sa.Uuid(), nullable=False),
    sa.Column('field_name', sa.Text(), nullable=False),
    sa.Column('line_key', sa.Text(), server_default='', nullable=False),
    sa.Column('match_method', sa.Text(), nullable=True),
    sa.Column('predicted_raw', sa.Text(), nullable=True),
    sa.Column('predicted_normalized', sa.Text(), nullable=True),
    sa.Column('expected_normalized', sa.Text(), nullable=True),
    sa.Column('grounded', sa.Boolean(), nullable=True),
    sa.Column('is_correct', sa.Boolean(), nullable=False),
    sa.Column('error_category', sa.Text(), nullable=False),
    sa.Column('scoring_version', sa.Text(), nullable=False),
    sa.Column('scoring_sha256', sa.String(length=64), nullable=True),
    sa.CheckConstraint("error_category IN ('none', 'missing', 'incorrect', 'wrong_field', 'hallucinated', 'invalid_json', 'infra_failure')", name=op.f('ck_field_score_error_category')),
    sa.ForeignKeyConstraint(['model_call_id'], ['model_call.id'], name=op.f('fk_field_score_model_call_id_model_call')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_field_score')),
    sa.UniqueConstraint('model_call_id', 'field_name', 'line_key', 'scoring_version', name='uq_field_score_call_field_line_version')
    )
    op.create_table('llm_call_ledger',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('purpose', sa.Text(), nullable=False),
    sa.Column('model_call_id', sa.Uuid(), nullable=True),
    sa.Column('experiment_run_id', sa.Uuid(), nullable=True),
    sa.Column('project_id', sa.Uuid(), nullable=True),
    sa.Column('provider', sa.Text(), nullable=False),
    sa.Column('model_id', sa.Text(), nullable=False),
    sa.Column('is_hosted', sa.Boolean(), nullable=False),
    sa.Column('attempt_no', sa.SmallInteger(), server_default='1', nullable=False),
    sa.Column('outcome', sa.Text(), nullable=False),
    sa.Column('failure_kind', sa.Text(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=True),
    sa.Column('output_tokens', sa.Integer(), nullable=True),
    sa.Column('cost_usd', sa.Numeric(precision=10, scale=6), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.CheckConstraint("failure_kind IS NULL OR failure_kind IN ('model', 'infra')", name=op.f('ck_llm_call_ledger_failure_kind')),
    sa.CheckConstraint("outcome IN ('ok', 'model_failure', 'infra_failure', 'budget_refused')", name=op.f('ck_llm_call_ledger_outcome')),
    sa.CheckConstraint("purpose IN ('extraction', 'research', 'chat', 'embedding', 'other')", name=op.f('ck_llm_call_ledger_purpose')),
    sa.ForeignKeyConstraint(['experiment_run_id'], ['experiment_run.id'], name=op.f('fk_llm_call_ledger_experiment_run_id_experiment_run')),
    sa.ForeignKeyConstraint(['model_call_id'], ['model_call.id'], name=op.f('fk_llm_call_ledger_model_call_id_model_call')),
    sa.ForeignKeyConstraint(['project_id'], ['project.id'], name=op.f('fk_llm_call_ledger_project_id_project')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_llm_call_ledger'))
    )
    op.create_index('ix_llm_call_ledger_is_hosted_created_at', 'llm_call_ledger', ['is_hosted', 'created_at'], unique=False)
    op.create_index('ix_llm_call_ledger_model_call_id', 'llm_call_ledger', ['model_call_id'], unique=False)
    # ### end Alembic commands ###
    _create_triggers()


def downgrade() -> None:
    _drop_triggers()
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index('ix_llm_call_ledger_model_call_id', table_name='llm_call_ledger')
    op.drop_index('ix_llm_call_ledger_is_hosted_created_at', table_name='llm_call_ledger')
    op.drop_table('llm_call_ledger')
    op.drop_table('field_score')
    op.drop_index('ix_model_call_run_status', table_name='model_call')
    op.drop_table('model_call')
    op.drop_index('ix_gold_label_sample_id', table_name='gold_label')
    op.drop_table('gold_label')
    op.drop_table('sample_variant')
    op.drop_table('gold_line')
    op.drop_table('analysis_run')
    op.drop_index('ix_research_sample_source_doc_group', table_name='research_sample')
    op.drop_index('ix_research_sample_dataset_id', table_name='research_sample')
    op.drop_table('research_sample')
    op.drop_index('uq_experiment_run_one_final_per_config', table_name='experiment_run', postgresql_where=sa.text("kind = 'final' AND status <> 'cancelled'"))
    op.drop_index('ix_experiment_run_status', table_name='experiment_run')
    op.drop_table('experiment_run')
    op.drop_table('research_dataset')
    op.drop_table('glossary_term')
    op.drop_table('experiment_config')
    op.drop_table('glossary')
    # ### end Alembic commands ###
