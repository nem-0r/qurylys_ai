# Research DB follow-up (Codex review #18, #19, #20 + schema gaps found while fixing #2/#8)

Status: proposal for a later migration (0005+). No migration was written in this pass
(0004 is owned by another agent). Everything below is against `0003_research_tables.py`.

## #18 Reparenting bypasses the frozen-dataset guard

Defect: `research_dataset_child_guard()` looks only at `NEW` on UPDATE. Updating a frozen
variant's `sample_id` (or a sample's `dataset_id`) to a row of a draft dataset passes, which
removes the row from the frozen dataset. There is also no lock, so a child insert can race a
concurrent freeze.

Proposed function (replaces the 0003 one; triggers stay as they are):

```sql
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
END $$;

-- gold_label.sample_variant_id must belong to the label's own sample (otherwise a label can
-- point into another, unfrozen sample):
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
END $$;
CREATE TRIGGER trg_gold_label_variant_consistency BEFORE INSERT ON gold_label
    FOR EACH ROW EXECUTE FUNCTION gold_label_variant_consistency();
```

Tests (integration, `tests/integration/test_research_db_guards.py`):
- freeze dataset A, import draft dataset B; `UPDATE sample_variant SET sample_id = <B sample>
  WHERE id = <A variant>` -> IntegrityError "frozen"; same for `gold_line`, `gold_label`
  (insert-only anyway) and `research_sample.dataset_id` A -> B and B -> A.
- moving a row between two draft datasets still works.
- gold_label with a variant of another sample -> IntegrityError.
- race: thread 1 `BEGIN; INSERT gold_line ...` (holds FOR SHARE), thread 2 freeze blocks until
  thread 1 commits; after commit the freeze's `content_hash` includes the line (or thread 1
  fails if the freeze committed first).

## #19 TRUNCATE and owner DDL bypass immutability

Defect: row triggers do not fire on TRUNCATE (`TRUNCATE llm_call_ledger` zeroes recorded
spend), and the application connects as the table owner, which can `ALTER TABLE ... DISABLE
TRIGGER` or drop them.

Proposal (two layers):

1. Statement-level TRUNCATE guards on every immutable/append-only research table:

```sql
CREATE OR REPLACE FUNCTION research_no_truncate() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% must not be truncated', TG_TABLE_NAME
        USING ERRCODE = 'integrity_constraint_violation';
END $$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['llm_call_ledger', 'gold_label', 'model_call', 'experiment_run',
                             'experiment_config', 'research_dataset', 'research_sample',
                             'sample_variant', 'gold_line', 'analysis_run'] LOOP
        EXECUTE format('CREATE TRIGGER trg_%1$s_no_truncate BEFORE TRUNCATE ON %1$I
                        FOR EACH STATEMENT EXECUTE FUNCTION research_no_truncate()', t);
    END LOOP;
END $$;
```

2. Separate roles: migrations run as `qurylys_owner`; the API/worker/CLI connect as
   `qurylys_app` (NOT owner, no superuser, no `pg_write_all_data`):

```sql
CREATE ROLE qurylys_app LOGIN;  -- password via deployment secret
GRANT USAGE ON SCHEMA public TO qurylys_app;
GRANT SELECT, INSERT ON llm_call_ledger, gold_label, analysis_run TO qurylys_app;
GRANT SELECT, INSERT, UPDATE ON research_dataset, research_sample, sample_variant, gold_line,
    glossary, glossary_term, experiment_config, experiment_run, model_call TO qurylys_app;
GRANT SELECT, INSERT ON field_score, boq_line_match TO qurylys_app;
REVOKE TRUNCATE, DELETE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM qurylys_app;
ALTER DEFAULT PRIVILEGES FOR ROLE qurylys_owner IN SCHEMA public
    REVOKE TRUNCATE, TRIGGER ON TABLES FROM qurylys_app;
```

   Product tables keep their current grants (DELETE where the product deletes). Config:
   `QURYLYS_DATABASE_URL` = app role; new `QURYLYS_MIGRATION_DATABASE_URL` = owner role for
   alembic only.

Impact on tests: the integration fixtures currently `TRUNCATE` research tables between tests
(`test_research_*.py`, conftest). With (1) they must reset differently, e.g. recreate the
database per module, or run the reset as owner with
`SET session_replication_role = replica` (superuser only; acceptable for the throwaway test
DB), or `DROP ... CASCADE` + `alembic upgrade` per session and per-test unique dataset names.

Tests:
- `TRUNCATE llm_call_ledger` (as app role and as owner) -> error, spend unchanged.
- as `qurylys_app`: `ALTER TABLE llm_call_ledger DISABLE TRIGGER ALL` -> insufficient
  privilege; `DELETE FROM llm_call_ledger` -> insufficient privilege (before the trigger).
- app role can still run the whole pilot e2e (import, freeze, run, score, analyze).

## #20 Configs remain mutable after a pilot references them

Defect: `experiment_config_guard()` only protects frozen rows. A draft config used by a
completed pilot can be edited in place (prompt, params, model), so the old pilot appears to
validate the changed config (DATA_MODEL: "A config row is never edited once any run
references it").

Proposed guard (replaces the 0003 function):

```sql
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
        RAISE EXCEPTION 'experiment_config % is referenced by a run: experimental inputs are '
                        'immutable, derive a new config', OLD.id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
```

Plus: `experiment_run_guard()` INSERT branch should `SELECT ... FROM experiment_config WHERE
id = NEW.config_id FOR SHARE` so a concurrent edit cannot slip between the reference check
and the run insert.

Tests:
- create config, create pilot run, then `UPDATE experiment_config SET params = ...` /
  `prompt_template_text` / `model_id` -> IntegrityError "referenced by a run".
- the same config can still be frozen (`freeze_config` only touches bookkeeping) and then
  marked superseded.
- a config with no runs stays editable; DELETE of a referenced config fails.

## Schema gaps that limited the #2 / #8 fixes (no new columns were added in this pass)

1. Fencing token: the runner now fences claims on `model_call.started_at` (stamped with
   `clock_timestamp()` at claim). A dedicated `model_call.claim_token uuid` column would be
   clearer and independent of timestamp resolution; add it and switch `_fenced()`.
2. Pre-call reservation (DATA_MODEL `llm_call_ledger.status started|succeeded|failed`,
   `reserved_cost_usd`, `raw_response`, `provider_request_id`, `price_*`): these columns do not
   exist in 0003, and the ledger is strictly append-only. Today the attempt is persisted on
   `model_call.attempts` before the request and the ledger row + terminal write are one
   transaction; an attempt lost between request and commit is reconciled at orphan recovery as
   an `infra_failure` ledger row with unknown cost. For BP-09 A4 (orphans count their
   reservation against the hosted budget) add: `status`, `reserved_cost_usd`, and either allow
   exactly one UPDATE `started -> succeeded|failed` in the append-only trigger, or use a
   two-row pattern (`reserved` row + `settled` row with `settles_id`). BudgetGuard spend =
   Σ cost + Σ reserved of unsettled rows.
3. `llm_call_ledger.outcome` CHECK could gain `orphaned` (now encoded as `infra_failure` +
   the fixed error text `experiments.ORPHAN_NOTE`).
4. Ollama digest verification before calls needs the provider to report the served digest
   (`/api/show` / `/api/tags`) — an `inference/` change; the runner then compares it with
   `experiment_config.model_digest` like the other identity fields.
