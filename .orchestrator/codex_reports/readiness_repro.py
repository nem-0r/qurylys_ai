"""Read-only source audit: injected OCR error and transaction-local PostgreSQL tables.

Run from backend/: uv run python ../.orchestrator/codex_reports/readiness_repro.py
No application tables, files or Qdrant collections are changed. Observations are
diagnostics, not passing regression tests or model-accuracy measurements.
"""

import json
import contextlib
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from qurylys.core.config import get_settings
from qurylys.document_processing.pipeline import PipelineResult, PipelineStatus, StageError
from qurylys.research.reconciler import _idle_runs
from qurylys.retrieval import indexing, page_text

observed = {}
failure = PipelineResult(
    status=PipelineStatus.FAILED,
    errors=[StageError(stage="ocr", page_no=1, error_type="SyntheticFailure", message="synthetic")],
)
with patch.object(page_text.pipeline, "run", return_value=failure):
    pages = page_text.pdf_page_texts("synthetic-not-opened.pdf", ocr=True)
observed["ocr_failure_returned_as_successful_empty_text"] = pages == ()

run_id = uuid.uuid4()
doc = SimpleNamespace(
    id=uuid.uuid4(), project_id=uuid.uuid4(), filename_original="synthetic.pdf",
    storage_key="synthetic", index_status="indexed", index_error=None,
)
session = MagicMock()
session.__enter__.return_value = session
session.get.return_value = doc
session.scalar.side_effect = [run_id, True, run_id]
session.execute.return_value.scalar_one_or_none.return_value = doc
index = MagicMock()
with contextlib.redirect_stdout(sys.stderr):
    result = indexing.index_document(
        doc.id, run_id, session_factory=lambda: session, storage=MagicMock(),
        index=index, embedder=SimpleNamespace(dim=4), text_source=lambda *_args: pages,
    )
observed["empty_failed_text_triggers_old_index_cleanup"] = index.delete_stale_for_document.called
observed["failed_text_index_result"] = {"status": result.status, "chunks": result.chunks}

captured = []

class CaptureSession:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def scalars(self, statement):
        captured.append(statement)
        return []

indexing.find_unindexed(CaptureSession)
engine = create_engine(make_url(get_settings().database_url).set(database="postgres"))
try:
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.exec_driver_sql("CREATE TEMP TABLE document (id uuid, status text, updated_at timestamptz, index_status text, index_version text, indexed_run_id uuid) ON COMMIT DROP")
            connection.exec_driver_sql("CREATE TEMP TABLE extraction_run (id uuid, document_id uuid, created_at timestamptz) ON COMMIT DROP")
            connection.execute(text("INSERT INTO document VALUES (:id, 'PROCESSED', now() - interval '3 hours', 'failed', NULL, NULL)"), {"id": doc.id})
            connection.execute(text("INSERT INTO extraction_run VALUES (:run, :doc, now() - interval '2 hours')"), {"run": run_id, "doc": doc.id})
            predicate = captured[0].whereclause.compile(dialect=engine.dialect, compile_kwargs={"literal_binds": True})
            observed["failed_null_version_selected_for_fresh_retry"] = connection.exec_driver_sql(f"SELECT {predicate} FROM document").scalar_one()

            connection.exec_driver_sql("CREATE TEMP TABLE experiment_run (id uuid, status text, started_at timestamptz, created_at timestamptz) ON COMMIT DROP")
            connection.exec_driver_sql("CREATE TEMP TABLE model_call (experiment_run_id uuid, status text, started_at timestamptz, finished_at timestamptz) ON COMMIT DROP")
            connection.execute(text("INSERT INTO experiment_run VALUES (:id, 'in_progress', now() - interval '3 hours', now() - interval '4 hours')"), {"id": run_id})
            connection.execute(text("INSERT INTO model_call VALUES (:id, 'terminal', now() - interval '2 hours', now() - interval '1 hour')"), {"id": run_id})
            with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                candidates = _idle_runs(db, idle_s=600)
            observed["terminal_only_idle_run_excluded_from_recovery"] = run_id not in candidates
        finally:
            transaction.rollback()
finally:
    engine.dispose()

print(json.dumps(observed, indent=2))
