codex
| # | Status | Evidence and remaining gap |
|---|---|---|
| 1 | **VERIFIED-FIXED** | Browser credentials removed: [client.ts:60](/Users/a1/qurylys_ai/web/src/lib/api/client.ts:60). Server token injection: [route.ts:68](/Users/a1/qurylys_ai/web/src/app/api/[...path]/route.ts:68); production UI protected by [Caddyfile:13](/Users/a1/qurylys_ai/infra/caddy/Caddyfile:13). Separate CSRF defect below. |
| 2 | **VERIFIED-FIXED** | Approve preserves `latest.resulting_value`; repeated approval of the same field returns without writing: [review.py:144](/Users/a1/qurylys_ai/backend/src/qurylys/documents/review.py:144). |
| 3 | **PARTIAL** | Table failures carry findings forward: [validation/service.py:502](/Users/a1/qurylys_ai/backend/src/qurylys/validation/service.py:502). However, contract `llm` failures are explicitly tolerated at [line 96](/Users/a1/qurylys_ai/backend/src/qurylys/validation/service.py:96): losing previously extracted LLM fields can still automatically resolve earlier findings. |
| 4 | **PARTIAL** | Production images and topology exist. BFF mode has incorrect environment wiring: [compose:170](/Users/a1/qurylys_ai/infra/docker-compose.prod.yml:170). Documented norms bootstrap also fails inside the image; see new findings. |
| 5 | **PARTIAL** | Backup/restore scripts and objectives exist, but ordinary-user restore breaks storage ownership: [restore.sh:41](/Users/a1/qurylys_ai/infra/scripts/restore.sh:41), [OPERATIONS.md:60](/Users/a1/qurylys_ai/docs/OPERATIONS.md:60). Research exports require additional persistence/backup configuration: [line 65](/Users/a1/qurylys_ai/docs/OPERATIONS.md:65). |
| 6 | **PARTIAL** | Unknown outcomes retain the blob, but a negative SELECT immediately authorizes deletion: [documents/service.py:367](/Users/a1/qurylys_ai/backend/src/qurylys/documents/service.py:367). Under MVCC, absence can race a COMMIT still completing on the original connection; deferred orphan cleanup remains necessary. |
| 7 | **VERIFIED-FIXED** | `make worker` now includes beat: [Makefile:35](/Users/a1/qurylys_ai/Makefile:35). Production has a separate mandatory beat service: [compose:150](/Users/a1/qurylys_ai/infra/docker-compose.prod.yml:150). |
| 8 | **PARTIAL** | Control and pipeline work are separated with correct task routes: [celery_app.py:35](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/celery_app.py:35). Indexing and research still share one solo worker: [compose:137](/Users/a1/qurylys_ai/infra/docker-compose.prod.yml:137); research batches remain 25 calls. |
| 9 | **PARTIAL** | Research reconciliation exists, but excludes an `in_progress` run with all calls terminal: [reconciler.py:63](/Users/a1/qurylys_ai/backend/src/qurylys/research/reconciler.py:63). Lost finalization remains unrecoverable automatically. |
| 10 | **PARTIAL** | Normal resume now preserves unexpired claims: [experiments.py:317](/Users/a1/qurylys_ai/backend/src/qurylys/research/experiments.py:317). The fixed 1,900-second lease is not renewed or derived from permitted timeout/retry settings: [invocation.py:78](/Users/a1/qurylys_ai/backend/src/qurylys/research/invocation.py:78). A sufficiently long live call can still be reclaimed. |
| 11 | **PARTIAL** | Validation reads a separate read-only REPEATABLE READ snapshot: [validation/service.py:306](/Users/a1/qurylys_ai/backend/src/qurylys/validation/service.py:306). It persists an input hash, but no input-version manifest or stale-result invalidation after concurrent changes: [line 574](/Users/a1/qurylys_ai/backend/src/qurylys/validation/service.py:574). |
| 12 | **PARTIAL** | Page-limit truncation is reported: [tables/extract.py:379](/Users/a1/qurylys_ai/backend/src/qurylys/document_processing/tables/extract.py:379). OCR table geometry remains unsupported, and scanned-BoQ detection depends on recognized headers/existing lines: [pymupdf_runner.py:177](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/pymupdf_runner.py:177). |
| 13 | **PARTIAL** | Run/version mismatch, missing-point sampling and rebuild exist: [indexing.py:301](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/indexing.py:301), [line 334](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/indexing.py:334), [line 400](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/indexing.py:400). Retry loops and repeated publication weaken recovery; below. |
| 14 | **VERIFIED-FIXED** | Real project-bound SQL implementation and paginated tool output: [agents/data.py:260](/Users/a1/qurylys_ai/backend/src/qurylys/agents/data.py:260), [tools.py:487](/Users/a1/qurylys_ai/backend/src/qurylys/agents/tools.py:487). |
| 15 | **PARTIAL** | Upload/process/reprocess share serialized job admission: [documents/service.py:175](/Users/a1/qurylys_ai/backend/src/qurylys/documents/service.py:175), [line 456](/Users/a1/qurylys_ai/backend/src/qurylys/documents/service.py:456). Upload/chat limits remain per process; review model calls still bypass shared heavy-work admission: [reviews.py:43](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/reviews.py:43). |
| 16 | **VERIFIED-FIXED** | Double-checked load lock and bounded inference semaphore: [embedder.py:113](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/embedder.py:113), [line 153](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/embedder.py:153). Concurrent-load tests passed. |
| 17 | **VERIFIED-FIXED** | Chat closes its request session before inference and supplies a session factory to tools: [chat.py:109](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/chat.py:109), [line 128](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/chat.py:128). Tool sessions close per call: [data.py:145](/Users/a1/qurylys_ai/backend/src/qurylys/agents/data.py:145). |
| 18 | **PARTIAL** | Validation inputs are batch-loaded: [validation/service.py:113](/Users/a1/qurylys_ai/backend/src/qurylys/validation/service.py:113). Review queue construction still performs per-field reads: [review_graph/backend.py:158](/Users/a1/qurylys_ai/backend/src/qurylys/agents/review_graph/backend.py:158), and every applied decision revalidates the project: [graph.py:190](/Users/a1/qurylys_ai/backend/src/qurylys/agents/review_graph/graph.py:190). |
| 19 | **PARTIAL** | Context-aware fitting exists, but converts the remaining token budget back into a character allowance: [prompt.py:130](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/prompt.py:130). This violates its own estimator for astral characters and ignores the configured output allowance; reproduced below. |
| 20 | **PARTIAL** | Stalled checkpoint recovery exists: [reviews.py:232](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/reviews.py:232). Decision replay uses heuristic comparisons rather than durable decision IDs; normalized corrections fail recognition: [backend.py:253](/Users/a1/qurylys_ai/backend/src/qurylys/agents/review_graph/backend.py:253). |
| 21 | **NOT-FIXED** | Automatic derived-data/checkpoint/reservation retention and global disk admission remain absent. The runbook explicitly records these gaps: [OPERATIONS.md:133](/Users/a1/qurylys_ai/docs/OPERATIONS.md:133). Container log rotation is useful but does not bound these stores. |
| 22 | **PARTIAL** | JSON logs, correlation, metrics and queue-aware worker/beat heartbeats exist. Readiness still omits storage and Qdrant capability checks: [main.py:151](/Users/a1/qurylys_ai/backend/src/qurylys/api/main.py:151). Logging and metrics defects remain below. |
| 23 | **PARTIAL** | Full-payload estimation improves the previous ratio, but remains heuristic and is reduced by advisory context metadata: [budget.py:172](/Users/a1/qurylys_ai/backend/src/qurylys/inference/budget.py:172). Settlement can exceed the reservation/cap: [line 300](/Users/a1/qurylys_ai/backend/src/qurylys/inference/budget.py:300). |
| 24 | **VERIFIED-FIXED** | Migration 0009 adds the requested document/job keyset, findings-order and research-ledger indexes: [0009:25](/Users/a1/qurylys_ai/backend/alembic/versions/0009_b1_query_indexes.py:25). PostgreSQL plans were not rerun in this review. |
| 25 | **PARTIAL** | 0009 uses concurrent creation and handles invalid leftovers: [0009:67](/Users/a1/qurylys_ai/backend/alembic/versions/0009_b1_query_indexes.py:67). 0008 immediately validates its CHECK: [0008:30](/Users/a1/qurylys_ai/backend/alembic/versions/0008_document_index_state.py:30); prior blocking migrations remain. Timeouts/maintenance guidance mitigate rather than remove the issue. |
| 26 | **PARTIAL** | Production image builds and architecture checks were added. Full-stack, crash/restore and real-model checks remain explicitly uncovered: [ci.yml:190](/Users/a1/qurylys_ai/.github/workflows/ci.yml:190). Unpinned CPU-torch fallback remains: [line 65](/Users/a1/qurylys_ai/.github/workflows/ci.yml:65). |
| 27 | **PARTIAL** | Shared errors moved down and import checks run, but API DTO coupling and ledger dependencies are grandfathered: [check_imports.py:145](/Users/a1/qurylys_ai/backend/scripts/check_imports.py:145). Check passed with eight exceptions and one allowed cycle. |
| 28 | **PARTIAL** | Status/API documentation is substantially updated. Deployment still documents obsolete BFF variable names: [DEPLOY.md:121](/Users/a1/qurylys_ai/docs/DEPLOY.md:121); the runbook incorrectly says Qdrant-loss detection is absent: [OPERATIONS.md:77](/Users/a1/qurylys_ai/docs/OPERATIONS.md:77). |

New findings, ranked below. Target: commits through `e5f9a32`; unrelated uncommitted changes were excluded from attribution.

1. **BLOCKING — Default production routing bypasses CSRF protection.**  
   [Caddyfile:29](/Users/a1/qurylys_ai/infra/caddy/Caddyfile:29), [findings.py:212](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/findings.py:212).  
   **Scenario:** A cross-site form POST from a browser with cached Basic credentials reaches a bodyless mutation such as validation. Caddy injects the API bearer token and routes directly to FastAPI, bypassing the BFF’s Origin/Fetch-Metadata checks. CORS does not prevent the mutation.  
   **Fix:** Route mutations through the BFF or enforce equivalent CSRF checks at the edge/backend.

2. **BLOCKING — Production BFF mode cannot reach/authenticate its upstream.**  
   [compose:170](/Users/a1/qurylys_ai/infra/docker-compose.prod.yml:170), [route.ts:53](/Users/a1/qurylys_ai/web/src/app/api/[...path]/route.ts:53), [route.ts:68](/Users/a1/qurylys_ai/web/src/app/api/[...path]/route.ts:68).  
   **Scenario:** Selecting `Caddyfile.bff` passes `API_INTERNAL_URL`/`API_TOKEN`, while Next reads `QURYLYS_API_URL`/`QURYLYS_API_TOKEN`. Requests default to localhost:8001 inside the web container and fail.  
   **Fix:** Align environment names and add a live Compose BFF smoke.

3. **BLOCKING — Failed OCR/re-extraction can erase a valid search index and report success.**  
   [page_text.py:18](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/page_text.py:18), [indexing.py:232](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/indexing.py:232).  
   **Scenario:** `pipeline.run()` records OCR/page errors, but `pdf_page_texts()` discards them. Empty/partial text proceeds to stale-point deletion and `indexed` status. An empty result becomes `indexed_chunk_count=0`, which subsequent count verification accepts. The error-to-empty conversion was reproduced.  
   **Fix:** Propagate coverage/errors and preserve the previous generation unless extraction completed successfully.

4. **BLOCKING — Documented restore loses container storage ownership.**  
   [restore.sh:41](/Users/a1/qurylys_ai/infra/scripts/restore.sh:41), [OPERATIONS.md:60](/Users/a1/qurylys_ai/docs/OPERATIONS.md:60), [local.py:21](/Users/a1/qurylys_ai/backend/src/qurylys/storage/local.py:21).  
   **Scenario:** An ordinary host user extracts the archive, then the documented root container performs `cp -a`. Host ownership is preserved into the volume. Storage directories are 0700 and originals 0400, so container UID 10001 cannot use them. The drill only counts files/tables.  
   **Fix:** Restore inside a container preserving numeric ownership, or explicitly restore UID/GID 10001; verify reading an original as the service user.

5. **SHOULD-FIX — Failed indexes can retry forever despite `max_retries=3`.**  
   [indexing.py:317](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/indexing.py:317), [tasks.py:108](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/tasks.py:108).  
   **Scenario:** An initial permanent failure leaves `index_version=NULL`. The version-mismatch OR condition selects it even with `index_status='failed'`, creating fresh tasks indefinitely and resetting Celery’s retry allowance.  
   **Fix:** Explicitly exclude failed attempts for the same target generation; persist bounded retry/backoff state.

6. **SHOULD-FIX — Reconcilers repeatedly publish work already waiting in the broker.**  
   [indexing.py:391](/Users/a1/qurylys_ai/backend/src/qurylys/retrieval/indexing.py:391), [reconciler.py:78](/Users/a1/qurylys_ai/backend/src/qurylys/research/reconciler.py:78).  
   **Scenario:** Publishing changes no durable dispatch timestamp/lease. During a long research batch or worker outage, each sweep republishes the same candidates. Index tasks repeat extraction/embedding because they have no completed-target shortcut.  
   **Fix:** Add durable dispatch leases/outbox state and an idempotent completed-target check before expensive work.

7. **SHOULD-FIX — Research reconciliation cannot recover lost finalization.**  
   [reconciler.py:63](/Users/a1/qurylys_ai/backend/src/qurylys/research/reconciler.py:63), [runner.py:606](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:606).  
   **Scenario:** The final call commits, then the process dies or PostgreSQL fails before `_finalize()`. Pending and started counts are both zero, so reconciliation never selects the still-`in_progress` run.  
   **Fix:** Reconcile terminal-only runs and finalize them idempotently.

8. **SHOULD-FIX — Prompt fitting violates its own token budget.**  
   [prompt.py:131](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/prompt.py:131), [stage.py:66](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/stage.py:66).  
   **Scenario:** Fitting accounts for astral surcharges in fixed instructions, then slices document characters without that surcharge. Reproduction produced **30,640 estimated tokens including reserves for an 8,192-token window**. The caller also always reserves 512 output tokens regardless of provider configuration.  
   **Fix:** Fit the completed payload using the estimator/tokenizer, pass the actual output limit, and reject impossible fixed overhead.

9. **SHOULD-FIX — Advisory context metadata reduces the spend reservation without limiting the request.**  
   [budget.py:183](/Users/a1/qurylys_ai/backend/src/qurylys/inference/budget.py:183), [openai_compat.py:110](/Users/a1/qurylys_ai/backend/src/qurylys/inference/openai_compat.py:110).  
   **Scenario:** `extra.context_tokens` caps estimated input cost, but the adapter sends the entire payload. A provider accepting a larger context can bill above that reservation; post-call truncation detection cannot undo billing. A mocked accepted response settled **0.00101 against a 0.0002 cap/reservation**.  
   **Fix:** Enforce the bound before sending and use provider-specific accounting or a defensible upper bound.

10. **SHOULD-FIX — Correction replay compares normalized storage against raw input.**  
    [review_graph/backend.py:253](/Users/a1/qurylys_ai/backend/src/qurylys/agents/review_graph/backend.py:253), [review.py:138](/Users/a1/qurylys_ai/backend/src/qurylys/documents/review.py:138).  
    **Scenario:** `120,00` commits as `120.00`; a crash before checkpoint persistence causes replay recognition to return false. The committed decision is reported rejected and its intended revalidation is skipped. Reproduced in memory.  
    **Fix:** Use durable decision IDs committed with business changes; normalize comparisons as an immediate correction.

11. **SHOULD-FIX — New exception logging leaks secrets/PII despite redaction.**  
    [logging.py:58](/Users/a1/qurylys_ai/backend/src/qurylys/core/logging.py:58), [line 105](/Users/a1/qurylys_ai/backend/src/qurylys/core/logging.py:105), [line 211](/Users/a1/qurylys_ai/backend/src/qurylys/core/logging.py:211).  
    **Scenario:** Redaction examines top-level key names before exception formatting. Exception messages, nested values and SQL parameters survive; the new failure hook also logs raw exception text. Synthetic bearer credentials and customer data remained verbatim in reproduced JSON logs.  
    **Fix:** Log safe error classifications; sanitize nested/formatted exception data and suppress sensitive SQL parameters.

12. **SHOULD-FIX — Arbitrary HTTP methods create unbounded metric cardinality.**  
    [metrics.py:110](/Users/a1/qurylys_ai/backend/src/qurylys/api/metrics.py:110).  
    **Scenario:** Every distinct method creates counter and histogram series, including unmatched 404 requests. Three arbitrary method strings produced three separate label sets in reproduction.  
    **Fix:** Map methods outside a fixed allowlist to `OTHER`.

13. **SHOULD-FIX — Metrics repeatedly aggregate the entire historical ledger.**  
    [metrics.py:178](/Users/a1/qurylys_ai/backend/src/qurylys/api/metrics.py:178), [line 282](/Users/a1/qurylys_ai/backend/src/qurylys/api/metrics.py:282).  
    **Scenario:** Every cache expiry runs historical COUNT/SUM/GROUP BY queries. Concurrent cache misses repeat them, and no scrape-specific database timeout bounds their duration. Cost grows with the unbounded ledger.  
    **Fix:** Maintain incremental aggregates, serialize refreshes and apply short database deadlines.

14. **SHOULD-FIX — Production norms bootstrap is incompatible with the image layout/network.**  
    [DEPLOY.md:69](/Users/a1/qurylys_ai/docs/DEPLOY.md:69), [fetch_norms.py:22](/Users/a1/qurylys_ai/backend/scripts/fetch_norms.py:22), [build_index.py:29](/Users/a1/qurylys_ai/backend/scripts/build_index.py:29).  
    **Scenario:** Under `/app/scripts`, `parents[2]` resolves to `/`; fetching attempts to create `/var/norms` as non-root. The index builder additionally defaults to localhost:6333 inside its container.  
    **Fix:** Configure a writable persistent norms directory and pass `http://qdrant:6333` explicitly.

15. **NIT — Worker/beat containers inherit an API-only healthcheck.**  
    [Dockerfile:63](/Users/a1/qurylys_ai/backend/Dockerfile:63), [compose:112](/Users/a1/qurylys_ai/infra/docker-compose.prod.yml:112).  
    **Scenario:** Healthy Celery containers probe their own nonexistent HTTP server and become `unhealthy`, confusing deployment checks.  
    **Fix:** Disable the inherited probe for non-API services or replace it with role-appropriate checks.

Validation: **139 targeted tests passed**. Five architecture-test fixtures could not start because temporary-directory writes are prohibited. The standalone import check passed. Full `uv run pytest -q` startup was blocked by the read-only cache/temp restrictions; PostgreSQL, Docker and real-model scenarios were not executed. No files were modified by this review.
