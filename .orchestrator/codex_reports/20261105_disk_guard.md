# Disk admission and staging cleanup — 2026-11-05

## Changes

- `storage/capacity.py`: configurable free-space reserve (256 MiB default) and aggregate storage ceiling (50 GiB default, zero disables ceiling). Count regular-file bytes without following symlinks; tolerate entries disappearing during concurrent promotion/discard/probes. Other traversal errors fail closed.
- `LocalStorage.stage`: check maximum stream size before consuming input, serialize staging across processes through a stable flock. Retain a per-file lease through inspection until promote/discard, including beyond cleanup grace.
- `jobs/service.py`: capacity admission before PDF/OCR/model pipeline execution; refusal follows existing bounded transient retry path (`storage_capacity`).
- Readiness reports `capacity-exhausted` with HTTP503 when maximum upload admission fails. Cached Prometheus storage gauges expose free/used/minimum/maximum bytes and admission availability, with source-error reporting.
- `storage/cleanup.py`: dry-run by default; 24-hour grace, successful DB-reference callback required, exact `upload-XXXXXXXX.part` names, descriptor-based no-follow traversal, regular/single-link checks, inode comparison and nonblocking lease check.
- DB-aware operator CLI resides in `documents/storage_maintenance.py` to preserve storage import boundaries: `python -m qurylys.documents.storage_maintenance`; explicit `--apply` required for deletion.
- Updated `docs/OPERATIONS.md`; added unit and integration regression tests.

## Verification performed

Existing backend virtualenv; integration DB isolated with `QURYLYS_TEST_DB=qurylys_test_disk_guard`. No model calls/downloads or services started.

- `cd backend && .venv/bin/pytest tests/unit/test_storage_capacity_cleanup.py tests/unit/test_storage_local.py tests/unit/test_sec_storage_review.py tests/unit/test_health.py tests/unit/test_capability_health.py -q`: **51 passed**, `var/readiness-disk-unit.log`.
- `cd backend && QURYLYS_TEST_DB=qurylys_test_disk_guard .venv/bin/pytest -m integration tests/integration/test_storage_admission.py tests/integration/test_b1_upload_commit.py tests/integration/test_b4_metrics.py -q`: **7 passed, 3 deselected**, `var/readiness-disk-integration.log`. Covers pre-pipeline refusal, preservation on upload refusal, uncertain-COMMIT original regression and metrics.
- `cd backend && .venv/bin/mypy src/qurylys/storage src/qurylys/api/capabilities.py src/qurylys/api/metrics.py src/qurylys/jobs/service.py src/qurylys/core/config.py`: **9 source files clean**, `var/readiness-disk-mypy.log` (before mechanical CLI relocation).
- Targeted Ruff on changed storage/config/API/jobs/CLI files and new tests: **clean** after CLI relocation.
- `cd backend && .venv/bin/python scripts/check_imports.py`: **1329 imports, 8 existing exceptions, 1 known cycle**, after moving DB-aware CLI into documents.
- `git diff --check`: clean.

Root is running combined final checks against stabilized source. Counts overlap other focused suites; do not sum them as independent coverage.

## Boundaries and unresolved policy

Admission is not a filesystem quota. Staging checks budget the maximum input size and serialize stream writing; pipeline admission does not forecast/reserve all future OCR, DB or isolation-temporary output. External writers and storage outside the configured root require separate monitoring. Capacity walks metadata in O(number of files); readiness is therefore no longer constant-work overall, although the tiny capability probes remain fixed-size. Metrics cache the result.

Cleanup never deletes originals, raw outputs, derived history, append-only audit rows or checkpoints. Legacy temporary names remain untouched. Negative DB lookup cannot prove an uncertain-COMMIT original safe to delete; retention/reconciliation of those originals and meaningful historical artifacts remains explicitly unresolved. No false closure of that policy is claimed.

**No cleanup was run against live storage.** Deletion tests used only temporary fixtures. No live originals were changed by this subtask. No commits or pushes were made.
