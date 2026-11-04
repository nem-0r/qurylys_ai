"""research immutability hardening, cross-process budget reservations, claim token, indexes

Revision ID: 0005
Revises: 0004

Implements .orchestrator/RESEARCH_DB_FOLLOWUP.md (#18-#20 + fencing token) and
.orchestrator/SECURITY_DB_FOLLOWUP.md (#1 budget reservations, #3 idempotency cleanup,
#4 sweeper indexes, #6 processed page count).

Limits (documented, not fixable by triggers): the table OWNER and superusers can still
`ALTER TABLE ... DISABLE TRIGGER`, drop triggers or use session_replication_role=replica.
Least-privilege deployment (run migrations as the owner, the app as a non-owner role):

    CREATE ROLE qurylys_app LOGIN;  -- password via deployment secret
    GRANT USAGE ON SCHEMA public TO qurylys_app;
    GRANT SELECT, INSERT ON llm_call_ledger, gold_label, analysis_run TO qurylys_app;
    GRANT SELECT, INSERT, UPDATE ON research_dataset, research_sample, sample_variant,
        gold_line, glossary, glossary_term, experiment_config, experiment_run,
        model_call TO qurylys_app;
    GRANT SELECT, INSERT, UPDATE ON llm_budget_reservation TO qurylys_app;
    GRANT SELECT, INSERT ON field_score, boq_line_match TO qurylys_app;
    REVOKE TRUNCATE, DELETE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public
        FROM qurylys_app;
    ALTER DEFAULT PRIVILEGES FOR ROLE qurylys_owner IN SCHEMA public
        REVOKE TRUNCATE, TRIGGER ON TABLES FROM qurylys_app;

Test/dev note: statement-level TRUNCATE guards also block `TRUNCATE ... CASCADE` of parents
(e.g. project -> llm_call_ledger). Throwaway test databases reset with
`SET LOCAL session_replication_role = replica` (superuser only).
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_TRUNCATE_TABLES = (
    "llm_call_ledger",
    "gold_label",
    "model_call",
    "experiment_run",
    "experiment_config",
    "research_dataset",
    "research_sample",
    "sample_variant",
    "gold_line",
    "analysis_run",
)

_NEW_FUNCTIONS = [
    """
    CREATE OR REPLACE FUNCTION research_dataset_child_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        ds_old uuid;
        ds_new uuid;
        frozen timestamptz;
    BEGIN
        IF TG_TABLE_NAME = 'research_sample' THEN
            IF TG_OP <> 'INSERT' THEN ds_old := OLD.dataset_id; END IF;
            IF TG_OP <> 'DELETE' THEN ds_new := NEW.dataset_id; END IF;
        ELSE
            IF TG_OP <> 'INSERT' THEN
                SELECT dataset_id INTO ds_old FROM research_sample WHERE id = OLD.sample_id;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT dataset_id INTO ds_new FROM research_sample WHERE id = NEW.sample_id;
            END IF;
        END IF;
        -- FOR SHARE serialises with the freeze (UPDATE research_dataset SET frozen_at = now()).
        SELECT max(frozen_at) INTO frozen FROM (
            SELECT frozen_at FROM research_dataset
            WHERE id IN (ds_old, ds_new) FOR SHARE
        ) d;
        IF frozen IS NOT NULL THEN
            RAISE EXCEPTION 'dataset is frozen: % on % rejected (old %, new %)',
                TG_OP, TG_TABLE_NAME, ds_old, ds_new
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END $$
    """,
    """
    CREATE OR REPLACE FUNCTION gold_label_variant_consistency() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.sample_variant_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM sample_variant v
            WHERE v.id = NEW.sample_variant_id AND v.sample_id = NEW.sample_id
        ) THEN
            RAISE EXCEPTION 'gold_label variant % is not a variant of sample %',
                NEW.sample_variant_id, NEW.sample_id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END $$
    """,
    """CREATE TRIGGER trg_gold_label_variant_consistency BEFORE INSERT ON gold_label
       FOR EACH ROW EXECUTE FUNCTION gold_label_variant_consistency()""",
    """
    CREATE OR REPLACE FUNCTION experiment_config_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        -- bookkeeping written by freeze_config(); everything else is an experimental input
        bookkeeping text[] := ARRAY['status', 'frozen_at', 'frozen_by', 'freeze_manifest',
            'freeze_sha256', 'normalization_sha256', 'scoring_sha256', 'analysis_plan_sha256',
            'schema_sha256', 'prompt_sha256', 'software_versions'];
    BEGIN
        IF TG_OP = 'DELETE' THEN
            IF OLD.frozen_at IS NOT NULL
               OR EXISTS (SELECT 1 FROM experiment_run r WHERE r.config_id = OLD.id) THEN
                RAISE EXCEPTION 'experiment_config % is referenced or frozen', OLD.id
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN OLD;
        END IF;
        IF OLD.frozen_at IS NOT NULL THEN
            IF NEW.status = 'superseded'
               AND (to_jsonb(NEW) - 'status') = (to_jsonb(OLD) - 'status') THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'experiment_config % is frozen', OLD.id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF EXISTS (SELECT 1 FROM experiment_run r WHERE r.config_id = OLD.id)
           AND (to_jsonb(NEW) - bookkeeping) <> (to_jsonb(OLD) - bookkeeping) THEN
            RAISE EXCEPTION 'experiment_config % is referenced by a run: experimental inputs '
                            'are immutable, derive a new config', OLD.id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END $$
    """,
    """
    CREATE OR REPLACE FUNCTION experiment_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
        -- FOR SHARE: a concurrent config edit cannot slip between this check and the insert.
        SELECT status INTO cfg_status FROM experiment_config
            WHERE id = NEW.config_id FOR SHARE;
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
    """
    CREATE OR REPLACE FUNCTION research_no_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION '% must not be truncated', TG_TABLE_NAME
            USING ERRCODE = 'integrity_constraint_violation';
    END $$
    """,
    *[
        f"""CREATE TRIGGER trg_{t}_no_truncate BEFORE TRUNCATE ON {t}
            FOR EACH STATEMENT EXECUTE FUNCTION research_no_truncate()"""
        for t in _TRUNCATE_TABLES
    ],
    """
    CREATE OR REPLACE FUNCTION purge_idempotency_records(retention interval DEFAULT '72 hours')
    RETURNS bigint LANGUAGE plpgsql AS $$
    DECLARE n bigint;
    BEGIN
        DELETE FROM idempotency_record WHERE created_at < now() - retention;
        GET DIAGNOSTICS n = ROW_COUNT;
        RETURN n;
    END $$
    """,
]

# Bodies of the 0003 versions, restored on downgrade.
_OLD_FUNCTIONS = [
    """
    CREATE OR REPLACE FUNCTION research_dataset_child_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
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
    """
    CREATE OR REPLACE FUNCTION experiment_config_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
    """
    CREATE OR REPLACE FUNCTION experiment_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
]


def upgrade() -> None:
    op.add_column("model_call", sa.Column("claim_token", sa.Uuid(), nullable=True))
    op.create_index(
        "ix_model_call_claim_token",
        "model_call",
        ["claim_token"],
        unique=False,
        postgresql_where=sa.text("status = 'started'"),
    )
    op.create_table(
        "llm_budget_reservation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("estimate_usd", sa.Numeric(precision=14, scale=6), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "estimate_usd >= 0", name=op.f("ck_llm_budget_reservation_estimate_nonneg")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_budget_reservation")),
    )
    op.create_index(
        "ix_llm_budget_reservation_open",
        "llm_budget_reservation",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("released_at IS NULL"),
    )
    op.create_index(
        "ix_idempotency_record_created_at", "idempotency_record", ["created_at"], unique=False
    )
    op.add_column("document", sa.Column("processed_page_count", sa.Integer(), nullable=True))
    # Backfill: pages that actually have a document_page row were processed.
    op.execute(
        """UPDATE document d SET processed_page_count = c.n
           FROM (SELECT document_id, count(*) AS n FROM document_page GROUP BY document_id) c
           WHERE c.document_id = d.id"""
    )
    for stmt in _NEW_FUNCTIONS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS purge_idempotency_records(interval)")
    for t in _TRUNCATE_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{t}_no_truncate ON {t}")
    op.execute("DROP FUNCTION IF EXISTS research_no_truncate()")
    op.execute("DROP TRIGGER IF EXISTS trg_gold_label_variant_consistency ON gold_label")
    op.execute("DROP FUNCTION IF EXISTS gold_label_variant_consistency()")
    for stmt in _OLD_FUNCTIONS:
        op.execute(stmt)
    op.drop_column("document", "processed_page_count")
    op.drop_index("ix_idempotency_record_created_at", table_name="idempotency_record")
    op.drop_index(
        "ix_llm_budget_reservation_open",
        table_name="llm_budget_reservation",
        postgresql_where=sa.text("released_at IS NULL"),
    )
    op.drop_table("llm_budget_reservation")
    op.drop_index(
        "ix_model_call_claim_token",
        table_name="model_call",
        postgresql_where=sa.text("status = 'started'"),
    )
    op.drop_column("model_call", "claim_token")
