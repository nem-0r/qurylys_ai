"""round-2 follow-ups: freeze lock covers re-parenting (#9), reservation provenance (#5)

Revision ID: 0007
Revises: 0006

- research_dataset_child_guard(): child rows (sample_variant, gold_line, gold_label) first take
  FOR SHARE on their parent research_sample row(s), then resolve the dataset. A concurrent
  re-parenting UPDATE of that sample needs the row's UPDATE lock, so it waits for (or is waited
  on by) the child writer; the child can no longer slip into a dataset frozen in between.
  Dataset locks are taken in id order (no lock-order deadlocks between two re-parenters).
- llm_budget_reservation.provider / model_id: lets an expired, never-released reservation be
  converted into a pessimistic llm_call_ledger charge (a worker that died after sending a paid
  request must not make its cost vanish).
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_BODY_HEAD = """
    CREATE OR REPLACE FUNCTION research_dataset_child_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        ds_old uuid;
        ds_new uuid;
        frozen timestamptz;
    BEGIN
"""
_BODY_TAIL = """
        -- FOR SHARE serialises with the freeze (UPDATE research_dataset SET frozen_at = now()).
        SELECT max(frozen_at) INTO frozen FROM (
            SELECT frozen_at FROM research_dataset
            WHERE id IN (ds_old, ds_new) ORDER BY id FOR SHARE
        ) d;
        IF frozen IS NOT NULL THEN
            RAISE EXCEPTION 'dataset is frozen: % on % rejected (old %, new %)',
                TG_OP, TG_TABLE_NAME, ds_old, ds_new
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END $$
"""
_SAMPLE_BRANCH = """
        IF TG_TABLE_NAME = 'research_sample' THEN
            IF TG_OP <> 'INSERT' THEN ds_old := OLD.dataset_id; END IF;
            IF TG_OP <> 'DELETE' THEN ds_new := NEW.dataset_id; END IF;
        ELSE
"""
_CHILD_NEW = """
            -- lock the parent sample(s) first: blocks a concurrent re-parenting UPDATE
            PERFORM 1 FROM research_sample
                WHERE id IN (
                    CASE WHEN TG_OP <> 'INSERT' THEN OLD.sample_id END,
                    CASE WHEN TG_OP <> 'DELETE' THEN NEW.sample_id END)
                ORDER BY id FOR SHARE;
"""
_CHILD_COMMON = """
            IF TG_OP <> 'INSERT' THEN
                SELECT dataset_id INTO ds_old FROM research_sample WHERE id = OLD.sample_id;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT dataset_id INTO ds_new FROM research_sample WHERE id = NEW.sample_id;
            END IF;
        END IF;
"""
_FN_NEW = _BODY_HEAD + _SAMPLE_BRANCH + _CHILD_NEW + _CHILD_COMMON + _BODY_TAIL
# 0005 body (no parent lock, unordered dataset lock)
_FN_OLD = (
    _BODY_HEAD
    + _SAMPLE_BRANCH
    + _CHILD_COMMON
    + _BODY_TAIL.replace("ORDER BY id FOR SHARE", "FOR SHARE")
)


def upgrade() -> None:
    op.execute(_FN_NEW)
    op.add_column("llm_budget_reservation", sa.Column("provider", sa.Text(), nullable=True))
    op.add_column("llm_budget_reservation", sa.Column("model_id", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_budget_reservation", "model_id")
    op.drop_column("llm_budget_reservation", "provider")
    op.execute(_FN_OLD)
