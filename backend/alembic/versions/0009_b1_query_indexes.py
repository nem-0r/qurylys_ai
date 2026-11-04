"""indexes that match the real list / aggregate queries (production review #24)

Revision ID: 0009
Revises: 0008

* document            (project_id, created_at DESC, id DESC)   keyset document list
* processing_job      (document_id, created_at DESC, id DESC)  job list + newest job per document
* validation_finding  (validation_run_id, created_at DESC, id DESC)  findings page
* llm_call_ledger     (experiment_run_id, attempt_no, created_at)    per-run cost sum / timeline

Built with CREATE INDEX CONCURRENTLY (no write lock on a populated table), so the statements run
outside the migration transaction. An interrupted concurrent build leaves an INVALID index of the
same name; it is dropped before the build is retried. The superseded narrower indexes are dropped
afterwards (their leading columns are a prefix of the new ones).
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

# (new index, table, columns, superseded index or None)
_INDEXES = (
    (
        "ix_document_project_id_created_at_id",
        "document",
        "project_id, created_at DESC, id DESC",
        "ix_document_project_id_created_at",
    ),
    (
        "ix_processing_job_document_id_created_at_id",
        "processing_job",
        "document_id, created_at DESC, id DESC",
        "ix_processing_job_document_id",
    ),
    (
        "ix_validation_finding_run_created_at_id",
        "validation_finding",
        "validation_run_id, created_at DESC, id DESC",
        None,
    ),
    (
        "ix_llm_call_ledger_run_attempt",
        "llm_call_ledger",
        "experiment_run_id, attempt_no, created_at",
        None,
    ),
)
# how the superseded indexes were defined (for downgrade)
_OLD = {
    "ix_document_project_id_created_at": ("document", "project_id, created_at"),
    "ix_processing_job_document_id": ("processing_job", "document_id"),
}

_DROP_IF_INVALID = """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
             WHERE c.relname = '{name}' AND NOT i.indisvalid) THEN
    DROP INDEX {name};
  END IF;
END $$
"""


def _create(name: str, table: str, columns: str) -> None:
    op.execute(_DROP_IF_INVALID.format(name=name))
    op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {table} ({columns})")


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        for name, table, columns, _ in _INDEXES:
            _create(name, table, columns)
        for _, _, _, old in _INDEXES:
            if old:
                op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {old}")
        op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        for old, (table, columns) in _OLD.items():
            _create(old, table, columns)
        for name, _, _, _ in _INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
        op.execute("RESET lock_timeout")
