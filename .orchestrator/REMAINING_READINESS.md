# Current readiness checklist

Independent read-only re-audit after the frontend handoff fixes and the applied
backend proposal/review fixes. Only this checklist was written. No suites,
models, deployments or services were started by this reviewer. Line references
refer to the current worktree, including pre-existing uncommitted changes.

This is a finite closure list. Separate data-safety/correctness requirements from
capacity improvements and explicitly human-gated research work. Passing a small
synthetic pilot does not establish production accuracy or thesis completion.

## A. Remaining actionable requirements

| Priority / source | Current evidence and concrete failure | Finite acceptance criterion |
|---|---|---|
| CLOSED P1 original safety | Ambiguous COMMIT preserves promoted blob even with negative fresh SELECT; known precommit failures still clean. | Applied; fault injection in test_b1_upload_commit.py. Uncertain orphans require safe later reconciliation. |
| CLOSED P1 duplicate dispatch | PostgreSQL token-fenced publication leases (a publish-rate limiter, not a work lock; expired rows purged after 1 day by the hourly beat purge; research republishes capped at 5 then the run is failed with a reason), expiry/publication recovery, completed-target generation-aware count shortcut. | Applied migration0010; test_dispatch_lease.py covers concurrency, expiry, broker failure, collection loss and same-count wrong generation. |
| CLOSED P1 live-call fencing | PostgreSQL session advisory lock keyed by claim token; reclaim tests lock under row lock; strict finite invocation parameter validation. | Applied; original force-resume ledger regression preserved. Explicit force overrides; stale writes fenced. Network partition is not an exactly-once billing guarantee. |
| CLOSED P2 snapshot freshness — original #11 + publication follow-up | Validation records immutable input manifest and checks a fresh snapshot under a transaction advisory guard shared with upload, field-review and extraction publication. Guard remains held through findings publication/commit; evaluation stays outside it. | `.orchestrator/codex_reports/20261105_freshness_guard.md`:14 focused +40 regression integration passed (overlapping existing evidence, do not sum into a total). Two deterministic tests start real review/extraction writers in `_persist` after final snapshot, observe PostgreSQL blocking until validator commits, then successful writer and unchanged historical manifest. Direct SQL writers must follow guard protocol; later committed edits require revalidation. |
| CLOSED P2 resource fairness — original #8 | Production index/research now have separate solo consumers and role heartbeat checks; base container ceilings12.69GiB fit16GiB with ~3.3GiB for host; no8GiB production promise. Optional local Ollama raises ceilings18.69GiB, documented24GiB host minimum or separate authorized endpoint. | `test_prod_worker_fairness.py`: topology/budget guard and two actual model-free Celery subprocesses; index task completes while research remains blocked. Compose config valid. Proof is consumer isolation, not measured production indexing latency, model quality, or deployed memory capacity. Test workers stopped. |
| CLOSED P2 review queue query cost — original #18 | Linked-field review sequences use one grouped field/run/review query; confirm/dismiss append status events and refresh current queue/report without full validation. Corrections still rerun all deterministic rules. | `var/review-queue-integrated-tests.log`: 25 passed (graph unit + real PostgreSQL graph/checkpoint/replay integration). Query-count regression: one field or many fields across re-extraction generations each require one SELECT; missing IDs omitted, unreviewed seq0, latest review seq2 inherited. Status-only tests prove unchanged run count and correct report statuses; correction test proves revalidation remains. |
| IMPLEMENTED P2 disk admission / staging cleanup; owner retention policy remains — original #21 | Configurable free-space/global thresholds reject LocalStorage staging before consuming input and job pipeline before native/OCR/model work. Readiness+cached metrics report capacity. Dry-run CLI cleans only exact abandoned staging names after grace, successful DB-reference check and nonblocking lease check; originals/derived/raw/audit are never removed. | `codex_reports/20261105_disk_guard.md`:51 focused unit,7 integration passed; final combined types/architecture clean. No live cleanup executed. Admission is not a hard filesystem quota and does not reserve unknown future pipeline/DB outputs; O(n) metadata scan. Uncertain-COMMIT orphan originals and meaningful history remain retained until an explicit safe reconciliation/retention policy; no false claim that negative SELECT makes deletion safe. |
| CLOSED P2 capability health — original #22 | Required storage probes create/write/fsync/read/remove only tiny unique files in tmp/originals/derived; failure503. Optional Qdrant `/readyz` has one-second transport timeouts/no retries, explicit disabled/unavailable state, degradation200 independent of worker policy; no model loading. | `var/readiness-capabilities-tests.log`: 64 focused passed. `var/readiness-capabilities-live.log`: new handler with real local DB/Redis/storage/worker/beat/Qdrant returned200/all ok (TestClient, primary API process unchanged). DB readiness now uses a fresh asynchronous2s connect/query deadline; real paused-Docker handler returned503 in4.13s and68 focused tests passed (`var/readiness-db-*.log`). Filesystem traversal assumes responsive local kernel; OS DNS limitations remain. Qdrant readiness is not collection completeness/quality. |
| CLOSED P2 CI reproducibility — original #26 | CI reads torch version from uv.lock and fails if that exact CPU wheel cannot install; no unpinned fallback. | `test_ci_torch_pin.py`: executes actual workflow install block with scripted installer; success and unavailable-wheel cases passed without any download. Included in 64 focused tests. Remote CI is not claimed. |
| CLOSED P3 doc drift — original #28 | OPERATIONS now describes sampled exact project/version/run count recovery and existing e2e script/CI invocation. | Reviewed against current source; same-generation/same-count corruption and remote CI evidence limitations remain explicit. |

## B. Bounded limitations, not new implementation blockers by themselves

| Source | Current state | Completion boundary |
|---|---|---|
| New #13 metrics aggregation | `api/metrics.py:138-141,186-195,290-299` still scans historical totals, but now has per-statement deadlines, serialized refresh, cached fallback and source-error indicators. Original concurrent-miss/unbounded-statement defects are fixed. | For the modest single-server pilot, retain explicit cache/deadline behavior and record scrape cost at expected ledger size. Incremental aggregates are a scale optimization, not automatically required to close the pilot. If a strict original acceptance demands incremental aggregates, scope that separately with an explicit expected-size benchmark. |
| Original #23 spend cap | Advisory context no longer shrinks reservation (`inference/budget.py:179-196`). `estimate_tokens_upper` remains a heuristic calibrated on local text; settlement records actual provider cost (`:309-324`) even if greater than held estimate. | Do not claim a mathematical strict hosted-spend ceiling for arbitrary providers. Before hosted final research, use provider-specific accounting/known upper bounds, configured output limits and adversarial payload tests, or explicitly enforce a supported-provider policy. Local/scripted pilot costs remain zero; hosted final spending is human-gated. Do not hide actual billed cost by clipping the ledger. |
| Original #25 migration duration | `0008_document_index_state.py:30-34` immediately validates a CHECK; prior migrations may hold locks. `0009` already uses concurrent indexes. | Empty-DB migration tests do not establish large-table safety. Before deployment over an existing populated database, rehearse on a representative restored copy with lock/statement deadlines and backup/rollback plan. Do not rewrite historical migrations merely to claim they were nonblocking. Fresh small pilot installs have a different exposure. |
| Original #26 runtime CI gaps | `.github/workflows/ci.yml:197-199` accurately excludes full deployed-stack crash/restore/real-model checks. Local frontend E2E has since passed, but it is not a CI run or production deployment proof. | Record actual remote CI result and one safe production-topology smoke/restore rehearsal when deployment resources are available. No need to build an unlimited observability/load-testing platform to close the current app. Real-model quality is a separate evaluated requirement. |
| Original #27 architecture exceptions | `backend/scripts/check_imports.py:132-170` documents API DTO coupling, extraction/DB wiring, and a known cycle. Import checker already enforces the listed boundary. | No new correctness/security defect established by these grandfathered exceptions. Keep the fixed exception list and tests; move DTO/wiring types only if required by a concrete feature/refactor, not as an open-ended readiness condition. |

## C. Re-audit disposition of round3 new findings1–15

Only genuinely remaining items are expanded above. This table prevents old
reviews from re-opening already-fixed code.

| New ID | Current disposition / evidence |
|---|---|
| 1 | Closed in source: Caddy routes only to BFF, which checks Origin/Fetch-Metadata. |
| 2 | Closed in source: compose web receives QURYLYS_API_URL/QURYLYS_API_TOKEN. |
| 3 | Closed by applied page_text coverage rejection; positive empty-index behavior preserved; focused regression distinguishes both cases. |
| 4 | Closed in source: restore extracts inside container and restores service UID/GID; deployment restore rehearsal remains a runtime gate. |
| 5 | Closed by failed-state exclusion before version mismatch; NULL/obsolete-version regressions pass. |
| 6 | Closed: durable token-fenced publication leases and completed-target generation shortcut, sectionA. |
| 7 | Closed by terminal-only reconciliation; regression finalizes90 terminal calls without invoking provider. |
| 8 | Closed in current dirty source: completed-payload fit includes astral surcharge and actual configured output reserve; prompt/stage regressions exist. |
| 9 | Closed reported under-reservation mechanism: context metadata no longer caps reservation; impossible floor-fit refused before sending. Residual provider-bound accounting is sectionB, not the old bug. |
| 10 | Closed immediate correction defect: canonical review normalization plus exact audit matching. Three meaningful original-method failures become passing regressions. Durable decision IDs remain a possible future stronger protocol, not required merely to fix normalized replay. |
| 11 | Closed reported leak mechanisms: recursive redaction, post-format exception scrubbing, safe task-failure classification (`core/logging.py:91-128,276-280`). Relevant tests cover synthetic secrets/SQL/PII patterns. Do not claim arbitrary free-text PII detection is perfect. |
| 12 | Closed: metrics method labels use a finite allowlist/OTHER; regression exists. |
| 13 | Mitigated by cache single-flight + DB deadlines; historical scan scale limitation documented in sectionB. |
| 14 | Closed in source: dedicated norms service/writable persistent path/configured Qdrant; CI image/config smoke checks exist. |
| 15 | Closed in source: worker/beat role-specific healthchecks replace inherited API probe. |

Requested original-table recheck: #3 closed by failed-LLM carry-forward (open and
confirmed findings preserved; later complete check may resolve). #6/#8/#10 are closed above;
#18/#21 remain in sectionA; #11/#22 and concrete #26/#28 source changes are closed above;
#23/#25/#26/#27 retain sectionB runtime/scale boundaries. No other old finding is being
silently treated as a fresh defect.

## D. Human/data gates and final verification

The app's remaining engineering tasks must not be confused with human evidence:
DECISIONS.md requires real reusable data, named independent annotators and
adjudicator, methodology approvals, preregistration and final real-model runs.
No code or synthetic test can fabricate those. VLM/PaddleOCR/heavy downloads and
hosted spend remain explicitly gated; they must not be started implicitly.

After sectionA fixes: run repository-prescribed lint/types/unit/integration and
migration gates; rerun affected synthetic browser flows after source stabilizes;
verify the intended ordinary runtime build, service liveness, clean response
errors and no leftover owned previews. Record actual commands/terminal results.
Then state readiness separately for local synthetic demo, bounded company pilot,
production deployment and thesis evidence. Mark full goal complete only when
the original requested tier and all explicit gates have evidence, not merely
because this checklist has no additional speculative suggestions.

## Current verification hold — 2026-11-05

Docker Desktop reports **manually paused**. Final combined integration reached a failure/error
then blocked; it is not a passing suite, and its first failure still needs diagnosis after Docker
resumes. Earlier scoped real-PostgreSQL proofs remain valid. No primary services restarted.
API8001 still runs prior code; main3100 still serves its preserved release build. Final migration
check, ordinary runtime refresh and affected browser workflow require Docker availability.
21 original files still have no matching bytes in the repository;4 exact originals were recovered
without changing DB records. Human research gates in sectionD remain unchanged.

- Seal/signature presence: wired into package inspection behind `QURYLYS_PACKAGE_PRESENCE_ENABLED` (default off, experimental); outputs only `unknown|candidates`, never authenticity; API end-to-end test in test_packages_api.py. Detector quality is NOT benchmarked. (2026-11-06 review follow-up).
