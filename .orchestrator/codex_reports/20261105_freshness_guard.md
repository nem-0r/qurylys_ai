# Validation publication freshness guard — 2026-11-05

Closed the independently reported window between the second input snapshot and
`_persist`/commit. A shared PostgreSQL transaction advisory guard now serializes
validation publication with application input writers. Validation acquires it
before the final independent snapshot and holds it through commit. Evaluation
remains outside this guard, so changes during evaluation still fail the manifest
comparison. Reviews (including `commit=False`), document insertion and extraction
publication hold the same guard through their transaction completion.

Lock order is validation lock, input guard, then job row where applicable. Upload
already holds admission before the input guard; validation/review/extraction do
not acquire admission. Existing failed-LLM carry-forward and manifests remain
unchanged. Results are historical snapshots: later edits require revalidation.
Direct SQL writers must participate in the guard protocol.

## Changed files

- `backend/src/qurylys/db/project_inputs.py`: shared transaction advisory guard.
- `backend/src/qurylys/validation/service.py`: guard before final snapshot through publication.
- `backend/src/qurylys/documents/review.py`: guard before reading latest review and writing.
- `backend/src/qurylys/documents/service.py`: guard before inserting document.
- `backend/src/qurylys/jobs/service.py`: guard before job row lock and extraction publication.
- `backend/tests/integration/test_validation_freshness.py`: real concurrent review and extraction writers started after final snapshot; PostgreSQL `pg_blocking_pids` proves they wait until validation commit. Historical manifest remains unchanged after the writer commits.

These files already contained other uncommitted work; that work was preserved.

## Executed verification

Evidence is tool terminal output; output was not redirected to log files.
From `backend/`:

```sh
QURYLYS_TEST_DB=qurylys_test_freshguard .venv/bin/pytest -q -m integration tests/integration/test_validation_freshness.py tests/integration/test_validation_failed_llm.py tests/integration/test_findings_api.py
```

Result: **14 passed**, 5 PyMuPDF/SWIG deprecation warnings, 5.04 seconds.

```sh
QURYLYS_TEST_DB=qurylys_test_freshguard .venv/bin/pytest -q -m integration tests/integration/test_api_review.py tests/integration/test_conc_review_consistency.py tests/integration/test_jobs_processing.py tests/integration/test_review_graph_integration.py tests/integration/test_b1_validation_snapshot.py tests/integration/test_b1_validation_incomplete.py tests/integration/test_b1_upload_commit.py
```

Result: **40 passed**, 5 PyMuPDF/SWIG deprecation warnings, 10.03 seconds.

```sh
.venv/bin/mypy src/qurylys/db/project_inputs.py src/qurylys/validation/service.py src/qurylys/documents/review.py src/qurylys/documents/service.py src/qurylys/jobs/service.py
```

Result: success, no issues in 5 source files.

From repository root:

```sh
backend/.venv/bin/ruff check backend/src/qurylys/db/project_inputs.py backend/src/qurylys/validation/service.py backend/src/qurylys/documents/review.py backend/src/qurylys/documents/service.py backend/src/qurylys/jobs/service.py backend/tests/integration/test_validation_freshness.py
backend/.venv/bin/ruff format --check backend/src/qurylys/db/project_inputs.py backend/src/qurylys/validation/service.py backend/src/qurylys/documents/review.py backend/src/qurylys/documents/service.py backend/src/qurylys/jobs/service.py backend/tests/integration/test_validation_freshness.py
git diff --check
```

Results: all Ruff checks passed; 6 files already formatted; diff check clean.
Earlier Ruff `--fix` sorted four imports and Ruff format formatted the test file.
No service restarts, external documents, model calls, downloads, commits or pushes.
