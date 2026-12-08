# Orchestrator board
Statuses: todo | doing | review | done | blocked. Owner: codex | sonnet:<agent> | haiku:<agent> | opus:main.
Every task is done only when its acceptance check was RUN and passed (record evidence).

## Current technical queue — 2026-11-13

- 20261113T185858Z: A07 owner job/attempt binding + locked admission; cancellation,
  reclamation, expired leases and unrelated active jobs refuse. Source1.1.0,
  old artifacts immutable.424VLM/2741fullunit passed,1skip,2subtests;
  lint/types/architecture passed.7PG collected only;8001ready503,3100research200.
  No dispatch/publication. Report codex_reports/20261113T185858Z.md.

- 20261113T184835Z: A07 persisted post-LLM snapshots + guard integration; exact values,
  methods/independent evidence retained;found model fields not requested again.
  Typed column residue refusal.400vision/2710fullunit passed (full before7final
  test-only additions),1skip,2subtests;lint/types/architecture passed.5PG collected
  only;8001ready503,3100research200.Owning-job/publication/reviews remain.
  Report codex_reports/20261113T184835Z.md.

- 20261113T184208Z: A07 not_found coherence: evidence/normalized candidate refuse before
  model admission.4pre-fix failures;367focused/2684fullunit passed,1skip,2subtests;
  final90stage includes extra positive control;lint/types/architecture passed.
  Validation1.1.3,old attempts immutable.8001ready503,3100research200. Owning-job/
  reviewed/post-LLM/approved model work remains. Report codex_reports/20261113T184208Z.md.

- 20261113T183653Z: A07 shared published-generation readers: annotation/index/sweeps
  now follow Analyzer/validation/assistant's job-pointer rule; no historical rewrite.
  17pre-fix failures;32actualSQL cases;256focused/2679fullunit passed,1skip,
  2subtests;lint/types/architecture passed.38integration collected only;8001ready503,
  3100research200. Owning-job publication/reviewed/post-LLM handling still pending.
  Report codex_reports/20261113T183653Z.md.

- 20261113T182948Z: A07 published-generation admission fence: newest run must
  equal analyzer/validation/assistant's newest non-NULL job pointer; no repairs.
  6pre-fix failures;8actual-SQL regressions;97focused/2647fullunit passed,1skip,
  2subtests;lint/types/architecture passed.5PGtests collected only;8001ready503,
  3100research200. Owning-job publication/consumer alignment still pending.
  Report codex_reports/20261113T182948Z.md.

- 20261113T132337Z: A07 durable historical candidate receipts (migration0022),
  guarded names-only append, frozen return after COMMIT and scoped recovery reads.
  Joint input snapshot; no detached generation/job-pointer mutation after read-only
  review found current-run consumer split.22new/89focused/2639fullunit passed,
  1skip,2subtests;lint/types/architecture passed.SQL generated only,2PGtests collected;
  8001ready503,3100research200. Product publication/owning-job integration remains.
  Report codex_reports/20261113T132337Z.md.

- 20261113T131039Z: A07 persisted evidence freshness: fixed unexpected/stale evidence
  passing value-only admission; fresh eager evidence/page loading and exact
  status/document/page/span/source/rounded-geometry checks.67focused/2617fullunit
  pass,1skip,2subtests;lint/types/architecture passed.API8001still503;3100research200.
  No DB/browser/model proof;publication/jobs/approved execution remain.
  Report codex_reports/20261113T131039Z.md.

- 20261113T130700Z: A07 current-state admission transaction added (READ COMMITTED,
  shared input guard, current DB fields/reviews/generation and original-byte checks).
  Review caught initial FK/advisory deadlock; Project NO KEY UPDATE correction,
  compiled lock regression and PostgreSQL interleaving test (collected only).
  46focused/2596fullunit pass,1skip;lint/types/architecture passed.8001still503;
  3100research200. Accepted publication/receipt, reviewed/post-LLM/owning-job handling,
  opt-in jobs and actual model execution remain. Report codex_reports/20261113T130700Z.md.

- 20261113T125613Z: A07 complete visible identifier evidence: skip substring hits,
  guard dotted components, require character coverage and full visible role context;
  literal-X masks cannot certify hidden text or invent opposite party roles.
  Validation1.1.2; old attempts refused/no rewrite/replay.163focused/2550fullunit
  pass,1skip;Ruff/format/mypy/architecture passed.API8001still503;3100research200.
  Publication/jobs/approved model execution remain. Report codex_reports/20261113T125613Z.md.

- 20261113T124854Z: A07 party-role guard now considers all independent supplied crops/pages;
  unlabelled first mention cannot hide later opposite-role label (3pre-fix failures).
  RU/KK/order/positive controls;validation1.1.1,old versions refused/no rewrite.
  147focused/2533fullunit pass,1skip;lint/types/architecture passed.API8001still503;
  3100research200 snapshot.Publication/jobs/approved model execution remain.
  Report codex_reports/20261113T124854Z.md.

- 20261113T124253Z: A07 per-crop text/role validation; original complete numeric,
  magnitude/date/duration boundaries verified after independent review; positive
  repeated evidence and offsets preserved. Artifact/validation1.1.0 explicit;
  immutable historical attempts refused without rewrite/replay.60stage/2521fullunit
  pass,1skip,2subtests;lint/types/architecture passed.API8001still503;3100research200.
  Publication/jobs/approved model execution remain. Report codex_reports/20261113T124253Z.md.

- 20261113T123005Z: A07 append-only trusted artifact references/migration0021; third
  executor transaction,verified DB-backed reader,failed/uncertain registration keeps
  evidence/no HTTP replay.303focused/2500fullunit pass,1skip;lint/types/architecture
  passed. PostgreSQL3tests collected only,migrationNOTapplied;API8001still503.
  Publication/jobs/model execution remain. Report codex_reports/20261113T123005Z.md.

- 20261113T122306Z: A07 permanent pre-HTTP UUID claim/migration0020; legacy
  ledger UUID refusal; independent read-only review correction.443combined tests
  before final extra SQLite test,24finalexecutor passed;lint/types/architecture
  and offlineSQL passed. PostgreSQL NOT run/migration NOT applied;API8001still503.
  Publication/jobs/model execution remain. Report codex_reports/20261113T122306Z.md.

- 20261113T121521Z: A07 joined per-instance one-shot invocation + private deep input
  snapshot + ledger/artifact flow; no jobs/publication. Read-only review found malformed
  HTTP200 private error leakage;5pre-fix failures reproduced/fixed.436focused passed,
  Ruff/format/mypy/architecture passed.API8001still503;3100research200. Durable
  pre-HTTP claim/publication/jobs/actual model execution remain. No services/models/
  APIwrites. Report codex_reports/20261113T121521Z.md.

- 20261113T120932Z: A07 one-shot ledger identity + successful ledger/artifact join;
  fixed actual compatible-response metadata reader mismatch.396focused passed;
  Ruff/format/mypy/architecture passed. PostgreSQL test collected only;API8001
  still503,3100research200. Publication fencing/jobs/model execution remain.
  No services/models/APIwrites. Report codex_reports/20261113T120932Z.md.

- 20261113T070214Z: A07 cooperative monotonic response budget added; slow trickles
  and late complete/empty responses refused, active socket calls not preempted.
  6pre-fix failures;7new cases;365focused,Ruff/format/mypy/architecture passed.
  API8001still503;3100research200 snapshot. Publication/jobs/approved model work
  remains;no services/models/APIwrites. Report codex_reports/20261113T070214Z.md.

- 20261113T065805Z: A07 vision HTTP response buffering fixed (identity-only,
  streamed1MiB limit, safe close/error ledger).14pre-fix failures;17new cases;
  358focused passed,Ruff/format/mypy/architecture passed. API8001still503;3100
  research200 snapshot only. Publication/jobs/approved model execution remain;
  no model/services/APIwrites. Report codex_reports/20261113T065805Z.md.

- 20261113T064342Z — immutable local vision attempt evidence
  Added bounded complete no-clobber vision attempt envelopes: exact raw/request/images,
  source/geometry/current-field binding, model config/versions and validation.25new
  synthetic cases;273focusedpassed;Ruff/format407files,mypy211src,arch1756imports passed.
  Invalid/ambiguous/unfinished answers cannot supply candidates; uncertain promotion
  retains destination. No models/jobs/DBpublication. A07stillpartial: verified artifact
  reads+transactional generation/ledger publication+opt-in jobs+approved model execution.
  API8001readiness503dependenciesunavailable/storageok;3100research200 snapshot only.
  No services/servers/models/APIwrites/corpus/original/raw/frozen/git/supervisor mutations;
  pre-existingdirtyworkpreserved. Native/runtime/browser/promotion/fullqueue/humangates/
  21originals remain;noGOAL_DONE.Report:codex_reports/20261113T064342Z.md.

- 20261113T063905Z: A07 verified PDF byte snapshot/source integrity binding added.
  210focused tests, Ruff/format405files, mypy210src, arch passed. No models/jobs.
  API8001still503;3100research200. Raw/model/provenance persistence, transactional
  publication fence and opt-in jobs remain. Report codex_reports/20261113T063905Z.md.

- 20261113T063429Z:A07pure missing-field request/answer guards added; no jobs/models.
  Exact digits/type/role/schema checks;in-region independent evidence only;all
  candidates require review.188focused,Ruff/format,mypy209src,arch passed.
  API8001still503;3100research200. Persistence/source binding/publication and
  opt-in invocation remain. Report codex_reports/20261113T063429Z.md.

- 20261113T061345Z: A08 partial: optional explicit-local Paddle3 benchmark adapter
  and fixed-input synthetic OCR harness implemented; no application engine changes.
  59focused tests, repository Ruff/format, mypy205src+script passed. Actual single
  Tesseract synthetic diagnostic6/7fields,CER0.50%;Paddle unavailable/no metrics.
  No heavy install/download/model execution; real comparison awaits approved assets.
  API8001still503;3100research200. No services/servers/git/supervisor changes.
  Report codex_reports/20261113T061345Z.md; fullqueue/acceptance gates remain.

## Current annotation review — 2026-11-13

- 20261113T060408Z: docs-only finite-queue reconciliation; A01–A06/A11 source
  capability corrected, acceptance gates retained.33links/15paths checked;
  14ordinary3100HTTP pass,API8001still503. Owner asked to resume paused Docker;
  no services/APIwrites. No new application tests/build or native acceptance.
  Report codex_reports/20261113T060408Z.md.

- 20261113T055939Z: late score POST no longer replaces a newer read snapshot;
  server time/ID ordering with microseconds.12pre-fix failures;76focused/1859
  fullweb+2skip,lint/types/isolatedbuild/finaltypes/14HTTP pass.API8001still503;
  no services/APIwrites.Build.next-annotation-score-order awaits promotion;
  native/current-client acceptance open.Report codex_reports/20261113T055939Z.md.

- 20261113T054845Z: acknowledged task creation now retains an immediate RU/KK
  Open link through failed/pending list GET; no POST replay/inferred identity.
  70 focused/1847 full web +2 skipped, lint/types/isolated build/14 HTTP pass.
  API8001 still503; Chrome launchSIGABRT/EPERM before pages. No API writes or
  services changed. Build .next-annotation-create-ack awaits promotion;
  current-client/native acceptance open. Report codex_reports/20261113T054845Z.md.

- 20261113T054439Z: acknowledged assignment retained after follow-up task503;
  successful cache only,newer submitted roles/refusal fences preserved,no POST
  replay.66focused/1843fullweb+2skip,lint/types/isolatedbuild/14HTTPpass.
  API8001still503;Chrome launchSIGABRT before page execution;no native/APIwrite
  acceptance.Build.next-annotation-assignment-ackawaitspromotion.
  Report codex_reports/20261113T054439Z.md.

- 20261113T053215Z: uncertain assignment POST now refreshes current task with GET;
  RU/KK notice, per-slot uncertainty, no automatic replay.24focused/1825fullweb
  +2skip,lint/types/isolatedbuild/14HTTPpass. API8001still503;Playwright Chrome
  launch SIGABRT/EPERM;no native acceptance. Build.next-annotation-assignment-loss
  awaits promotion;no services/APIwrites. Report codex_reports/20261113T053215Z.md.

- Repeated lost responses now retain an earlier possible committed head until
  confirmed replacement; 2pre-fix failures,28focused,1769fullweb+2skip,
  lint/types/isolatedbuild and14ordinary3100HTTP pass. API8001still503;
  no services or real-label writes. Build.next-annotation-repeated-loss awaits
  promotion; native/freshAPI acceptance open. Report20261113T051538Z.md.

- First-response-loss annotation recovery fixed: current draft retained, uncertain
  attempted units protected, fresh reopening reads committed heads/submission.
  1765fullweb+2skip,26focused,lint/types/isolatedbuild and14HTTP3100 passed.
  No API label writes; Docker Desktop manually paused explains readiness503.
  Build.next-annotation-uncertain-save awaits coordinated promotion; native and
  fresh API acceptance open. Report codex_reports/20261113T051046Z.md.

## Current annotation review — 2026-11-12

- 20261112T151820Z: metadata cannot hide rejected dates/amounts; value edits cannot
  hide invalid evidence pages.6 pre-fix failures;1727 full web passed+2skipped;
  lint/types/isolatedbuild,2 synthetic actual BFF/API flows,14 ordinaryHTTP pass.
  No labels/scores/models. Build.next-annotation-error-ownership awaits promotion;
  native/mobile/compiled-client acceptance and runtime worker-isolation proof
  remain open. Report codex_reports/20261112T151820Z.md.

- Publication cache coherence fixed in source (report20261112T143450Z): task-list
  progress/agreement/disputes refresh after labels and adjudication; immutable
  score snapshots retained.1663 full web tests+5 final targeted/2 real BFF source
  DOM checks pass; final lint/types/isolated build pass. Promotion and native
  browser acceptance pending;API8001 degraded/beat missing, no service changes.

## Public-document test — 2026-11-06

| Item | Owner | Status | Acceptance / evidence |
|---|---|---|---|
| Collect and locally test approximately100public construction PDFs | codex | done |101unique originals/hash/size/mode verified;55contract/42estimate/4other heuristic labels;101accepteduploads and terminal jobs; report `docs/REAL_DOCS_EVAL.md`, dated local snapshots |
| Real BoQ numeric persistence/grouping failures | Claude backend | todo |16DataError failures; independent normalized-range incompatibility proven on2files; preserve raw/evidence/partial results and reject merged numeric groups; concrete proposals in report |
| Real-layout extraction gaps and coverage reasons | Claude backend | todo |customer0/55,contractor1/55,currency5/55;32/42estimates have0rows; scanned-table/page-cap/schema/role proposals in report; presence is not accuracy |
| Large BoQ bounded UI rendering | codex | review |100cards/page;30focused+918frontendpassed/2skipped+lint/types/build; actual2490-rowBFFsnapshot traversed inRU/KKDOM; newbuild .next-boq-pagination awaits orchestrator3100promotion and browseracceptance; report20261106T143547Z.md |
| Final browser acceptance in current sandbox | environment / next verification | blocked |2Playwright tests abort at Chrome launch SIGABRT/EPERM before page execution;14HTTP+105jsdom checks pass; no browser-layout/PDF-pixel claim |

This product test is not thesis evidence. Real reuse rights, independent gold, final research and
the expanded full project queue remain open. Current Claude backend ownership is recorded in
`CLAUDE_TO_CODEX.md`; older paused-Claude text below is historical.

## Current audit — 2026-11-05
The historical log below is retained as history. Latest authority: CURRENT_CHECKPOINT.md,
REMAINING_READINESS.md and docs/QUALITY_VERIFICATION_2026-11-05.md. Backend scope is authorized;
Claude is paused. Never restore the obsolete NEXT_PUBLIC_API_TOKEN guidance: the current BFF
attaches the token only on the server. Migration head is0010. No commits/push are authorized.

Current code checks:1226backendunit+267integration passed; frontend829tests/lint/types/build;
ordinary3100/8001 live synthetic upload/evidence/review/validation-2 passed. These checks predate
the two new unfinished integrations below; record their final verification separately.

| Item | Owner | Status | Acceptance |
|---|---|---|---|
| Production field-name consistency in assistant prompts/tools/eval fixtures | codex | done |82focusedtests +3actualQwenanswers with correctpage/bbox; source/metric nuance in completion audit |
| Per-stage job status API → RU/KK UI (PRD F03) | codex:api_error_qa | done |latest-attempt stages; real partialpipeline/API+RU/KKrender regressions; actual390pxbrowser verification |
| Research Lab persisted CSV/JSON export API → UI (PRD F09) | codex:chat_qa | done |authenticated pinned/hash-verified downloads; DB-lifecycle/API/UI tests +actualbrowserdownloads |
| Qdrant client/server compatibility | codex | done |client1.15.1/server1.15.4;1238unit+30affectedintegration+mypy163+frozenlockcheck pass |
| Historical missing originals | owner/source needed | blocked |21exact PDF bytes by storedSHA256/size;4alreadyrestored; never fabricate/delete history |
| Real-data/research/VLM/Paddle/production acceptance | owner/data/environment gates | blocked |DECISIONS.md approvals, real independentgold, finalruns, targetdeployment evidence; no fake results |

## W1 — vertical slice (target 2026-11-10)
| ID | Task | Owner | Status | Acceptance |
|---|---|---|---|---|
| W1-01 | Frontend shell + design system + mock layer | codex | done | lint/typecheck/build/vitest pass; visual check |
| W1-02 | Commit docs (BP, PRD, arch, data model, API, ADR-006/007) | opus:main | done | committed |
| W1-03 | Cross-doc consistency review (BP ↔ DATA_MODEL ↔ API ↔ brief) | sonnet:code-reviewer | done | findings list; fixes applied |
| W1-04 | DB models W1 (project, document, document_page, processing_job, job_attempt, extraction_run, extracted_field, field_evidence, field_review) + Alembic initial migration | sonnet:backend-engineer | done | `alembic upgrade head` on docker pg; unit tests |
| W1-05 | Storage abstraction (local FS, sha256, immutable originals, safe paths) | sonnet:backend-engineer | done | tests incl. path traversal, duplicate |
| W1-06 | Projects + documents API (upload multipart, size/type validation, dedupe → 409/200, 202 + job) | sonnet:backend-engineer | done | API tests; problem+json errors |
| W1-07 | Celery app + process_document task + job state machine + idempotency | sonnet:backend-engineer | done | duplicate-delivery test; illegal transition test |
| W1-08 | PyMuPDF inspection + text blocks + bbox (rotation-normalized, top-left points) | sonnet:ai-inference-engineer | done | tests: rotated page, empty PDF, corrupt PDF, scanned detection |
| W1-09 | Rule-based contract field extraction (RU/KZ regex: number, date, amount, parties, deadline) + evidence | opus:main design / sonnet impl | done | golden synthetic fixtures RU+KZ |
| W1-10 | Synthetic contract PDFs generator (RU, KZ, mixed, rotated) | haiku:docs-writer→sonnet | done | fixtures in datasets/synthetic |
| W1-11 | Fields/pages/file endpoints + review (append-only) | sonnet:backend-engineer | done | API tests |
| W1-12 | Wire frontend Document Analyzer to real API, highlight evidence | codex | done | E2E: upload → see highlight |
| W1-13 | Independent review of W1 | codex review + sonnet:code-reviewer | done | blocking findings fixed; latest evidence docs/COMPLETION_AUDIT_2026-11-05.md |
| W1-14 | Owner explanation + exercise (Russian) | codex | done | delivered in codex_reports/OWNER_WALKTHROUGH_20261105.md; linked in completion handoff |

## W2 — LLM layer + Research Path A (target 2026-11-17)
LlmProvider (mock/ollama/hosted) + BudgetGuard; structured extraction schemas; research tables; dataset import + provenance; glossary; condition variants; gold annotation workflow (2 reviewers); experiment config freeze; randomized runner with repetition idempotency; normalization; scoring; bootstrap CI; exports; pilot run (5 excerpts) — HUMAN GATE before freeze.

## W3 — OCR/BoQ/VLM/RAG (target 2026-11-24)
Scan detection, OCR engine benchmark (Tesseract vs PaddleOCR), OpenCV preprocessing, BoQ tables, Decimal validation, contract↔BoQ comparison (dated VAT), Qwen3-VL regions (HUMAN GATE download), embeddings + Qdrant + norms corpus, retrieval eval.

## W4 — Agent + LangGraph + hardening (target 2026-12-03)
LangChain tools + tool-calling eval; LangGraph review with interrupt/checkpoint; CI; security review; README/demo; final 540-call run (HUMAN GATE).

## Log
- 2026-11-03: M0 done (commit 2785b26). Docs written by agents. Codex W1-01 running.
- 2026-11-03 iter1: docs committed (163e2d7); dispatched backend-core (W1-04..07,11), pdf+rules+synthetic (W1-08..10), doc consistency review (W1-03).
- 2026-11-03 iter2: W1-03 review done (40 items) → W1 code fixes sent to backend agent; research items in DOC_REVIEW_BACKLOG.md; redis noeviction set.
- 2026-11-03 iter3: W1-08/W1-10 + rules verified (114 passed, ruff/mypy clean) and committed.
- 2026-11-03 iter4: W1-01 web verified (lint/typecheck/build ok, vitest 34/34, screenshots ok) and committed. Follow-up: RU number format (comma decimal), decimal-string money in mocks.
- 2026-11-03 iter5: backend core verified (177 unit + 26 integ) and committed. Next: wire real pipeline (adapter), /process /reprocess /cancel, zombie fencing, Content-Length guard.
- 2026-11-03 iter6: pipeline wired (e5f52b6, 184u+49i). Codex PDF review 21 findings → fix agent running. Research protocol + ANALYSIS_PLAN committed. inference contracts committed. Dispatched W2: inference adapters+BudgetGuard, evaluation (scoring/bootstrap), research DB+freeze+runner; Codex W1-12 (frontend↔real API) via codex_run.sh.
- OWNER DECISIONS pending before freeze: D6 reviewers, D11 temp 0, D12 contrasts, D13 Holm, D14 MIXED rule, D17 annotators/κ, D18 BoQ description, D26 pre-registration email.
- 2026-11-03 iter7: inference (009a2a8) and 21 PDF/rules fixes committed (265u+49i). RAG agent dispatched.
- 2026-11-03 iter8: evaluation (6b453f6), celery solo + storage_root bugs found by real-worker E2E (60bb439), W1-12 web↔API committed and browser-verified. Codex on UX fixes (structured values). W1 vertical slice DONE except W1-13 review + W1-14 lesson.
- 2026-11-03 iter9: research module (3625703) and RAG (retrieval commit) verified+committed. KK retrieval weaker (MRR 0.50) → hybrid BM25 candidate. Norms license: OWNER decision before public release.
- 2026-11-03 iter10 (after limit reset 23:50): OCR (bfac08d) + web UX (bdf6ed6) committed; research-integration agent resumed; dispatched BoQ+validation (owns migrations), LangChain assistant, Codex Research Lab UI.
- iter11: research integration+CLI committed; fixed normalize idempotence bug (v1.1.0). Codex running: Research Lab UI + research review + security review (high effort).
- iter12: Codex goal loop started (.orchestrator/codex_goal_loop.sh): Codex owns web/ + read-only reviewer; orchestrator verifies & commits each iteration (reports in .orchestrator/codex_reports/). Stop: touch .orchestrator/CODEX_STOP.
- iter13: BoQ+validation verified (152u+37i, alembic 0004 clean); commit deferred until security agent finishes (shared jobs/service.py, api/main.py).
- iter14: assistant UI (bba2230) committed+browser-verified; LangGraph review graph verified (14u+5i); dep fix langchain-core 1.7.4 / uuid-utils<1 committed. Pending combined commit: BoQ+validation+review_graph after security agent finishes (shared files).
- iter15: combined commit 5b7f527 (BoQ+validation+findings, LangGraph review, security hardening 21/23). Verified 609u+103i (research excluded), mypy 134 files.
- NEXT (for Codex lane): web client must send `Authorization: Bearer $NEXT_PUBLIC_API_TOKEN` when configured (backend QURYLYS_API_TOKEN); Validation UI on findings API; Review session UI on /reviews API.
- NEXT (backend): migration 0005 from .orchestrator/SECURITY_DB_FOLLOWUP.md + RESEARCH_DB_FOLLOWUP.md after research-fix agent finishes.
- iter16 (after 2nd limit reset): Codex goal loop did 5 iterations (validation UI, auth, BoQ rows, review UI, cancel) → committed eef8b7d (vitest 329). Codex reproduced 3 HIGH concurrency bugs → fix agent dispatched. API restarted (reviews routes live). Research-fix agent resumed.
- NEXT (Codex lane): review resume for 'correct' must send expected_field_seq (from interrupt payload field_seqs) — backend now 422/409 otherwise.
- iter17: committed concurrency fixes (e2398f1), migration 0005 (74ebe07), beat purge+processed_page_count (b102641), Codex Research Lab persisted analysis (5219420, vitest 352). Dispatched: product LLM extraction fallback, hybrid BM25+dense retrieval with held-out eval. Remaining gated: real LLM (Ollama/hosted), VLM, PaddleOCR, real dataset+annotators.
- iter18: hybrid retrieval (ff21fe7), LLM extraction fallback (7912450), migration 0006 (df0cb7e), Codex review seq UI (843ba64). All W1–W4 code features built & verified (912u+182i, vitest 373). Dispatched: performance benchmark. Remaining gated on owner: real LLM, VLM model, PaddleOCR, real dataset + annotators.
- iter19: perf fix (ba846c2), Codex it8 (aa0503c), README (d549576). Codex round-2 review: 19 findings (2 blocking budget) → two fix agents (r2a budget/research/migration 0007; r2b llm-extraction/isolation/validation/chat).
- iter20: round-2 fixes committed (b1bc5d8 budget/research/0007, 3c87300 llm/isolation/chat; 949u+196i). Codex RU/KZ locale UI committed + browser-verified (vitest 453).

- 2026-11-06 Codex public-corpus UI follow-up: validation now loads 50 findings on demand instead of fetching/mounting all16865; run-pinned navigation and direct deep links, separate full-field cache.125focused/full930passed+2skipped,lint/types/buildpass;actualBFF+2RU/KKDOMchecks and14HTTPchecks each preview/ordinary. Owned3120closed;nativeChrome accessdenied,visualacceptanceopen. Report20261106T144651Z. NextClaudehandoffcoverage/optionalflags/subtype;backendownedbyClaude,baselinepreserved.
- 2026-11-06 21:40 real-docs: commits 067e354 (contract rules), c62a5e2+f4ad0f1 (BoQ range/grouping/schema/doc-type gating), 7b28bbf (UI flags). reprocess2 101/101 terminal, 0 FAILED (baseline 16). Open: local-estimate form misclassified as summary (agent running), summary estimates surfaced; Codex at limit until ~01:14.
- 2026-11-06 22:20 2085d1c local-estimate form + summary rows. reprocess3: 101/101, 0 FAILED, 87 COMPLETED/14 PARTIAL; complete items 11115 (10336 consistent); zero-line estimates 23->7. Validation 41477 findings (90% of 8304 line_arithmetic = whole-tenge rounding) -> noise-reduction agent running.
- 2026-11-06 23:40 3de6f4c validation noise, 7d4e3e8 per-doc carry-forward, 16bed54 bulk persist (941s->2s). Real project revalidation 140s: 29917 findings = 10270 fresh + 19647 carried from 14 permanently-partial docs (page cap/scanned) -> page-scoped carry-forward agent running.
- 2026-11-07 00:35 9dd3128 cost_component; reprocess4 101/101 0 FAILED; validation 7229/88 err 8.4s; 7d12abd eval report. Agent: borderless unit overflow/signature rows/thousand evidence.
- 2026-11-07 00:56 4f50e32 tables unit overflow/signature/thousand evidence; reprocess5 0 FAILED, validation 6123/88 err 7.6s; index 99/101 (1270-page doc fails -> agent).
- 2026-11-07 01:10 b7c7fc8 large-doc partial indexing; all 101 indexed (9845 chunks). Retrieval smoke on real corpus: 8 RU/KK queries, term in 5/5 top hits each, page_no on all.

- 2026-11-06T20:20:36Z Codex: real-document UI counters/flags/schema grouping/summary rows/cost
  units and precision details implemented.990unitpassed+2skipped;lint/types/build;4GET-only
  real-corpusRU/KKchecks and14HTTPnew/14ordinarypassed. Build.next-real-ui awaitingpromotion;
  owned3120closed. Validation server-wide filters absent; stageinfo/not_foundUIpending.
  Report20261106T202036Z.md; no reprocess/validation/model/backendwrites.

- 2026-11-06T20:28:01Z Codex: server-wide validation filters wired in RU/KK with pinned/cancelled pagination,
  mock parity and honest global counters.998unitpassed+2skipped;lint/types/build;6GET-onlyrealUI
  checks ordinary/new and14HTTPeach. Owned3120closed;new.next-validation-filtersawaitspromotion.
  Fieldreason/stage-successnoteAPIhandoff remains; report20261106T202801Z.md.

- 2026-11-06T20:31:26Z Codex: validation list/deep-link GET cancellation fixed (two pre-fix
  counterexamples);35focused/1001fullpassed+2skipped,lint/types/build;6actualGET-onlyRU/KK
  real-corpuschecks+14HTTPnew/14ordinary. Owned3120closed;.next-validation-cancelawaits
  promotion;browservisualacceptanceunverified. Report20261106T203126Z.md.

- 2026-11-06T20:35:20Z Codex: remaining F-20 finding review controls named;23existing
  lifecycle tests/lint/types/isolatedbuildpass;2GET-only real-projectRU/KKdialogchecks and
 14HTTPnew/14ordinarypass. Owned3120stopped;build.next-finding-formawaitspromotion;
  nativebrowseracceptanceopen. Report20261106T203520Z.md.

- 2026-11-06T20:39:11Z Codex: analyzer stale field/row links explicitRU/KK;4pre-fixfailures,
  30focused/1006fullpassed+2skipped,lint/types/build;8GET-onlyrealUIordinary/8new+14HTTPeach.
  Owned3120closed;.next-source-linkawaitspromotion;browserpixelsunverified. Report20261106T203911Z.md.

- 2026-11-06T20:44:08Z Codex: PDF source focus once per selection, preserving zoom/resize/
  manual-navigation controls.4pre-fixfailures;46focused/1014fullpassed+2skipped,lint/types/
  buildpass;10GET-onlyactualcorpusUIchecks eachordinary/new+14HTTPeach. PDF paint simulated;
  nativeacceptanceopen. Owned3120closed;.next-pdf-focusawaitspromotion;report20261106T204408Z.md.

- 2026-11-06T20:48:05Z Codex: directRU/KKPDFpagejump withbounds andfocus/source
  preservation;8prefeaturefailures,54focused/1022fullpassed+2skipped;lint/types/buildpass.
 10GET-onlycorpusUI/14HTTPnew/14ordinarypass;owned3120closed;.next-pdf-jumpawaits
  promotion;nativebrowseracceptanceunverified. Report20261106T204805Z.md.

- 2026-11-06T20:52:15Z Codex: unavailablePDFsourcepage nowexplicitRU/KK afteractualbounds;
  9prefixtestfailures;63focused/1031fullpassed+2skipped;lint/types/buildpass;10GET-only
  actualDTOchecks/simulatedPDFpaint and14HTTPeachnew/ordinarypass. Owned3120closed;
  .next-pdf-source-boundsawaitspromotion;nativeacceptanceopen. Report20261106T205215Z.md.

- 2026-11-06T21:01:58Z Codex: known field-review history preserved during concurrent
  newer pagination;2pre-fixcases/17focusedpassed. Initialfullsuite10timeouts under
  concurrentbuild; final2workerfull1043passed+2skipped;lint/types/buildpassed.
  12GET-onlycorpusUI+14HTTPnew/14ordinarypass;owned3120closed;promotion/browserpending.
  Report20261106T210158Z.md;backend/model/corpuswritesabsent;fullqueueopen.
- 2026-11-07 02:00 4b08a90 OCR tables experimental (off). 43fabba Codex web (number formatter, flags, summary rows); 3100 promoted; validation UI shows 6 123.

- 2026-11-06T21:11:36Z Codex: package failed reconciliation preserves mounted row
  drafts; RU/KK uncertainty and send fence until successful GET; committed version
  changes retain context fence.2pre-fixfailures/4finalcases;1053passed+2skipped;
  lint/types/buildpass;12GET-onlycorpusUI+14HTTPnew/14ordinarypass;owned3120closed;
  .next-package-readbackawaitspromotion;nativebrowserunverified. Report20261106T211136Z.

- 2026-11-06T21:15:40Z Codex: RU/KK experimental OCR source/low-confidence flags localized;4 pre-fix failures/35 focused/1057 full passed+2 skipped;lint/types/isolated build pass.12 GET-only real-corpus checks each ordinary/new+14 HTTP each;owned3120 stopped; .next-ocr-flags awaits promotion;native browser acceptance open. Report 20261106T211540Z.md.

- 2026-11-06T21:25:07Z Codex: delayed validation pagination preserves moved focus;
 4pre-fixfailures/28finalfocusedpassed;1066fullpassed+2skipped before2extra tests;
 lint/types/isolatedbuildpassed;12GET-onlycorpus+14HTTPeachordinary/newpassed.
 Owned3120closed;buildawaitspromotion;nativeacceptanceopen. Report20261106T212507Z.md.

- 2026-11-07T08:53:04Z Codex: final history-page keyboard retry focus fixed;
  2pre-fix/24focused/1072fullpass+2skip;lint/types/isolatedbuild passed;12GET-only
  corpusUI+14HTTP ordinary3100pass. Initial pausedrun22failures retained. Integrated
  independently by orchestrator87e10a8;noCodexcommit/server. Nativeacceptanceopen.
  Report20261107T085304Z.md;fullqueue/gates remain.

- 2026-11-07T09:00:26Z Codex: finding/analyzer row labels aligned via display-only+1;
  2pre-fixRU/KKfailures,61focused/1080fullpass+2skip;lint/types/isolatedbuildpassed.
  16GET-onlycorpusUI+14HTTP each3100/new3120pass;owned3120closed,promotion/native
  acceptancepending. Report20261107T090026Z.md;fullqueue/gatesremain.

- 2026-11-07T09:11:24Z Codex: finding drafts pin displayed version; newer GET/
  conflict/lost-response versions require explicit new decision, preserve comment
  and reset focus.2pre-fix/1088fullpass+2skip;lint/types/isolatedbuildpassed.
 20GET-onlycorpusDOM+14HTTP each3100/new3120pass;owned3120closed,promotion/native
 acceptancepending. Report20261107T091124Z.md;fullqueue/gatesremain.

- 2026-11-07T09:16:25Z Codex: finding failed GET retains draft/form/focus; send/reset blocked
  until authoritative GET;retry focus retained.2pre-fix/1092fullpass+2skip;lint/
  types/isolatedbuildpass;20GET-onlycorpusDOM+14HTTPeach3100/new3120pass.
  Owned3120closed;promotion/nativeacceptancepending.Report20261107T091625Z.md.

- 2026-11-07T09:20:49Z Codex: analyzer cached drafts preserved after failed fields GET; read
  fences + modal retry.4pre-fix/1096fullpass+2skip;lint/types/build;22GET-only
  corpusDOM+14HTTP each3100/3120pass;owned3120stopped,promotion/nativepending.
  Report20261107T092049Z.md;fullqueue/gatesremain.

- 2026-11-07T09:25:30Z Codex: review-session correction draft retained after failed GET;
  RU/KK notice/retryfocus/writefence.2pre-fix/1098fullpass+2skip;lint/types/build;
  24GET-onlycorpusDOM+14HTTPeach3100/new3120pass;previewclosed,promotion/native
  pending. Report20261107T092530Z.md;fullqueue/gatesremain.

- 2026-11-07T09:29:00Z Codex: failed session GET retains cached decision drafts;
  localized notice/write+recoveryfence/retryfocus.4newprefail+existingcase;50focused/
  1102fullpass+2skip;lint/types/isolatedbuild;24GET-onlycorpusDOM+14HTTP each3100/
  new3120pass. Previewclosed,promotion/nativepending.Report20261107T092900Z.md.

- 2026-11-07T09:32:25Z Codex: localized failed-session start guidance replaces raw
  exception text; recovery semantics retained.12pre-fix/60focused/1112fullpassed+
  2skipped;lint/types/build;24GET-onlycorpusDOM+14HTTP each3100/new3120passed.
  Previewclosed;promotion/nativeacceptancepending.Report20261107T093225Z.md.

- 2026-11-07T09:42:03Z Codex: failed validation-list GET retains filters/open
  review drafts; RU/KK snapshot notice/retryfocus.2pre-fix/1120fullpass+2skip;
  lint/types/build;28GET-onlycorpusDOM+14HTTPeach3100/new3120pass. Previewclosed;
  promotion/nativeacceptancepending.Report20261107T094203Z.md;fullqueue remains.

- 2026-11-07T09:46:34Z Codex: later/filtered validation-page refresh failure now preserves
  cards/comment/focus;4pre-fix/1126fullpassed+2skip;lint/types/buildpassed.
  30GET-onlycorpusDOM+14HTTPeach3100/new3120pass;owned3120closed;promotion/native
  acceptancepending.Report20261107T094634Z.md;fullqueue/gatesremain.

- 2026-11-07T09:51:01Z Codex: transient document-metadata GET retains analyzer
  draft/BoQpage/deep-link identity;401/403/404blockcache;RU/KKnotice/retryfocus.
  3pre-fix/1129fullpass+2skip before2extraauthcases;final13navigationpass;
  lint/types/build;32GET-onlycorpusDOM+14HTTPeach3100/3120pass. Owned3120closed;
  promotion/nativepending.Report20261107T095101Z.md;fullqueue/gatesremain.

- 2026-11-07T09:56:40Z Codex: cached analyzer access refusal fixed;12pre-fixfailures;1146fullpass+2skip;lint/types/build;34GET-onlycorpusDOM+14HTTPeach3100/new3120pass. Owned3120closed;promotion/nativepending. Report20261107T095640Z.md;fullqueue/gatesremain.

- 2026-11-07T10:01:51Z Codex: cached validation access refusal fixed;11pre-fixfailures;1157fullpass+2skip;lint/types/build;36GET-onlycorpusDOM+14HTTPeach3100/new3120pass. Owned3120closed;promotion/nativepending. Report20261107T100151Z.md;fullqueue/gatesremain.

- 2026-11-07T10:12:31Z Codex: analyzer/validation refusal survives retry503 until
  successful query read;26pre-fix/111focused/1175fullpass+2skip;lint/types/build;
  36GET-onlycorpusDOM+14HTTPeach3100/new3120passed. Previewclosed,promotion/native
  acceptancepending.Report20261107T101231Z.md;fullqueue/gatesremain.

- 2026-11-07T10:20:05Z Codex: package cached report access refusal fixed;
  6 pre-fix failures, 24 focused passed / 1 skipped, 1193 full passed / 2 skipped;
  lint/types/isolated build; 38 GET-only corpus DOM + 14 HTTP each 3100/new 3120
  passed. Preview closed; promotion/native acceptance pending. Report
  20261107T102005Z.md; full queue/human gates remain.

-2026-11-07T10:24:08Z Codex: unknown BoQ schema fallback localized RU/KK;6pre-fix/43focused/1199fullpassed+2skipped;lint/types/build;40GET-onlycorpusDOM+14HTTPeach3100/new3120pass. Previewclosed;promotion/nativepending. Report20261107T102408Z.md;fullqueue/gatesremain.

- 2026-11-11T12:49:18Z Codex: page-only PDF focus fixed (source independently integrated521c357);4pre-fix/1209fullpass+2skip;lint/types/buildpass;final40GET-onlycorpusDOM3100pass after independent infrastructure restoration. Preview3120 absent;native acceptance open;report20261111T124918Z.md.
- 2026-11-11 Docker was down (PG 5432 taken by other project) -> QURYLYS_PG_PORT=5433; 521c357 Codex UI. NEW: Lab annotation feature (spec .orchestrator/ANNOTATION_SPEC.md): backend agent + guidelines agent + Codex UI.
- 2026-11-11 language gap: contracts 0 RU/7 KK/48 mixed, estimates 37 RU/0 KK/5 mixed -> batch2 collection agent (KK/RU contracts, KK estimates).
- 2026-11-11 0e631d6 eval backend, 4379a29 annotation UI (1260 vitest), browser-checked KK. Follow-up agent: comment field (0017), value validation, ag-1 dash bug, guidelines sync.
- 2026-11-11 annotation READY: 9125a12 language breakdown, cdd4bdd single-annotator (0018). batch2 70 docs processed (171 real docs total). Pilot tasks (single, blind): contracts 01a1cb52-58dc (15), BoQ 01a1cb52-58f3 (10).
- 2026-11-11 5a0f251 supervisor stall watchdog. Production robustness audit started: (1) scan-degradation benchmark (measure-only), (2) RU/KK vocabulary audit + Kazakh-letter/homoglyph/OCR folding.

-2026-11-11T18:01:40Z Codex: annotation review fixed B/manual adjudication
 evidence incorrectly inherited from A;10pre-fixfailures;1289fullpass/2skip,
 lint/types/build;2realBFFRU/KKadjudications+40GET-onlycorpuschecks;previewclosed.
 Native/mobile/fullannotationacceptance remainopen;report20261111T180140Z.md.

- 2026-11-11T18:19:21Z Codex: annotation metrics task ownership/authoritative GET
  fixed;4pre-fixfailures;73focused/1313fullpass+2skip;lint/types/buildpass.
  2realBFFRU/KKchecks+40GET-onlycorpuschecks;previewstopped,promotion/nativepending.
  Report20261111T181921Z.md;fullqueue/humangatesremain.

- 2026-11-11T19:07:52Z Codex: annotation tab keyboard fixed;4pre-fix/125focused/1371fullpassed+2skip;lint/types/build;2GET-onlyBFFchecks+14HTTPeach3100/3120;previewstopped,promotion/nativepending. Report20261111T190752Z.md;fullqueue/gatesremain.

- 2026-11-11T19:11:14Z Codex: localized raw annotation document kinds RU/KK + safe fallback;2pre-fix/127focused/1373fullpassed+2skip;lint/types/build;2GET-onlyBFFchecks+14HTTP each3100/3120;previewstopped/promotion+nativepending. Report20261111T191114Z.md;fullqueue/gatesremain.
- 2026-11-12 1411572 robust scans+tolerant RU/KK (benchmark 75->94% correct, WRONG 3.6->1.2%); real corpus no regression (reprocess6 = reprocess5). 371befd field flags+review rules (0019). e5d110a Codex annotation UX. 3100 promoted.

- 2026-11-11T19:30:59Z Codex: annotation evidence bbox navigation fixed;6pre-fix/1395fullpass+2skip,lint/types/build;2GET-onlyBFF+14HTTP each3100/3120;previewstopped,promotion/nativepending.Report20261111T193059Z.md.Fullqueue/gatesremain.

- 2026-11-11T19:34:38Z Codex: annotation create cached-document read fence fixed;8pre-fix/153focused/1403fullpass+2skip,lint/types/build;2GET-onlyBFFRU/KK+14HTTPeach3100/3120;previewclosed,promotion/nativepending.Report20261111T193438Z.md.Fullqueue/gatesremain.

- 20261111T193915Z Codex: annotation create pending settings/document freeze+status;4pre-fix/157focused/1407fullpass+2skip;lint/types/buildpass;2GET-onlyBFFRU/KK+14HTTPeach3100/3120;previewstopped,promotion/nativepending.Report20261111T193915Z.md;fullqueue/gatesremain.

## 2026-11-12 (Claude) — real-docs reprocess 7 audit → fixes
- reprocess7: 171 docs, 0 failures (125 COMPLETED / 46 PARTIAL). Batch-1 findings identical to previous run on the same docs; total 18254 incl. batch 2.
- e3d05f3 field-flag findings for BoQ header fields (customer flag was silently dropped).
- d375d4e indexing: ocr_low_quality is a quality note, not missing text (8 real scans had dropped out of search). ad08331 single-page ocr_timeout -> partial index (`partial:page_skipped:ocr_timeout`). All 171 real docs indexed; /health/ready all ok.
- 5de77bb BoQ: "в т.ч. затраты труда машинистов, экипаж N чел." rows (own unit+qty) = cost components (were ~105/199 arithmetic errors + double-counted in sums); machine-name head line after them is prefixed to the next item (was truncating names).
- Running: reprocess8 + validate to measure. Do NOT edit backend/src until it finishes.

- 20261112T004307Z Codex: annotation create pins submitted project through external workspace
  change;4pre-fix/161focused/1411fullpass+2skip;lint/types/build;4GET-backedBFF
  RU/KKchecks each3100/3120+14HTTPeach;noactualPOST. Previewstopped130/refusal
  verified,promotion/nativepending.Report20261112T004307Z.md.Fullqueue/gatesremain.

- 20261112T004736Z Codex: annotation identity transition review closed by8RU/KK
  cached+delayed-save cases; existing app passes/no defect.172focused+2GET-only
  realBFF role/PDF-source checks,lint/types/isolatedbuildpass. No previews/writes
  to corpus/backend/models/labels. Native/mobile acceptance remains;report
  20261112T004736Z.md. Fullqueue/humangatesremain.

## 2026-11-12T00:51:27Z — annotation sample navigation

BoQ PDF now opens first sampled page, with keyboard-focusable RU/KK shortcuts to
all sample pages even after submission.4 pre-fix failures;233focused/1423fullpass+
2skip;lint/types/isolatedbuild/postbuildtypes/diffcheckpass.2GET-onlysyntheticBFF
checks+14HTTPordinary3100;8001ready200. No tasks/labels/scores/uploads/models/
corpus/backendwrites or service changes. Existingdirtyworkpreserved;buildawaits
promotion;native/mobile/compiledclient/PDFpixelsunverifiedafterprior denial.
Fullqueue/humangates/originalsremain;report20261112T005127Z.md;noGOAL_DONE.

- 20261112T005625Z Codex: current-page annotation evidence now requires successful
  PDF paint;loading/navigation/failure revoke attachability,existing evidence
  retained.4pre-fix/239focusedpass;1427fullpass+2skip before final2tests;lint/types/
  isolatedbuild pass.6GET-onlyBFF+14HTTP3100;8001ready200;no servers/model/corpus/
  backend/labels writes. Promotion/nativepending;report20261112T005625Z.md.

- 20261112T010002Z Codex: PDF evidence gestures now own exact painted canvas +
  pointer; page/zoom changes and lost capture cannot save stale bbox.3pre-fix,
  1433fullpassed+2skip;lint/types/isolatedbuild;14HTTP3100+8001ready200. No services/
  corpus/backend/models/labels writes. Promotion/native acceptance pending;
  report20261112T010002Z.md. Fullqueue/humangates remain.

## 2026-11-12T01:04:20Z — annotation zero-area evidence

Fixed straight/edge-clamped/rounding-collapsed PDF gestures saving unusable bbox;
page-only evidence retained.4 pre-fix failures;247focused/1437fullpass+2skip;
lint/types/isolatedbuild/postbuildtypes/diffcheckpass.14HTTP3100+8001ready200.
No services/corpus/backend/models/labels/original/git/supervisorwrites; existing
dirtyworkpreserved. Build awaits coordinated promotion;native/mobile/compiled
client/PDFpixels unverified after prior denial. Report20261112T010420Z.md;
fullqueue/humangates/21originalsremain;noGOAL_DONE.

## 2026-11-12T01:08:39Z — annotation PDF gesture unit ownership

Fixed drag/preview following a different active annotation field/BoQ cell;
A→B→A cancels gesture without touching saved evidence.3 pre-fix failures;
252 focused/1442 full passed+2 skipped;lint/types/isolatedbuild/postbuildtypes/
diffcheck pass.14 HTTP3100+API8001ready200. No servers/service/backend/corpus/
models/labels/original/git/supervisor writes; dirty work preserved. Build awaits
coordinated promotion; native/mobile/compiled-client/PDFpixels remain unverified
after prior explicit browser denial. Full queue/human gates/21 originals remain;
no GOAL_DONE. Report20261112T010839Z.md.

## 20261112T012018Z — annotation PDF edit availability

Disabled misleading PDF selection layer during save/after submission; gesture/
preview cannot survive disable→enable.8pre-fixfailures;277focused/1450fullpassed+
2skipped;lint/types/isolatedbuild/postbuildtypes/diffcheckpass.2GET-onlyexisting
syntheticBFF/source-DOMchecks+14HTTP3100;API8001ready200. No tasks/labels/scores/
uploads/models/corpus/backend/services/original/git/supervisorwrites;no servers.
Build.next-annotation-pick-lock awaits promotion;native/mobile/compiledclient/
PDFpixelsunverified after prior denial. Existingdirtyworkpreserved;fullqueue/
humangates/21originalsremain;noGOAL_DONE. Report20261112T012018Z.md.

## 20261112T012443Z — annotation dispute PDF sources

A/B evidence can now open saved page+bbox in lazy original-only viewer; drafts
preserved, refused metadata fences cached PDF.2pre-fixfailures;287focused/
1460fullpassed+2skip;lint/types/isolatedbuild/postbuildtypes/diffcheckpassed.
2GET-onlysynthetic realBFF/source-DOM checks with actual original/blob cleanup;
14HTTP3100passed;API8001ready200. No newtasks/labels/scores/uploads/models/corpus/
backend/original/raw/frozen/git/supervisorwrites or servers. Dirtyworkpreserved;
buildawaitspromotion;native/mobile/compiledclient/PDFpixelsunverifiedafterprior
denial. Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261112T012443Z.md.

- 2026-11-12T01:28:56Z codex: fixed nested dispute PDF/adjudication forms (unintended POST on page submit). 2 pre-fix failures;289focused/1462fullpassed+2skip;2extra actual-viewer tests;lint/types/isolatedbuild;2GET-only realBFF and14HTTP checks pass. Build awaits promotion/native acceptance; report20261112T012856Z.md. No corpus/model/backend/service/git writes.

- 2026-11-12T01:34:56Z Codex: received A/B corrections now fence stale adjudication until explicit review;4pre-fix/297focused/1470fullpassed+2skip;lint/types/isolatedbuild;2GET-onlyBFF+14HTTP3100,8001ready200. Backend expected-basis transaction guard proposed in20261112T013456Z.md;promotion/native acceptance pending. No model/corpus/backend/service/git writes.


## 2026-11-12T01:41:50Z — annotation JSONL export

- Connected existing backend export to task detail: exact JSONL via BFF, RU/KK
  current-task/filter semantics, progress/error/retry, duplicate-click guard,
  navigation/refused-read abort+late-result fence and Blob URL cleanup.
-11focused/1481fullpassed+2skip;lint/types/isolatedbuild/finalchecks pass.
  2GET-only existing-synthetic task-detail source-DOM/BFF checks verify bytes and
  unchanged score lists;14HTTP3100+API8001ready200. No newtasks/labels/scores/
  uploads/models/corpus/backend/original/git/supervisor/server writes.
- CUA Chrome selection explicitly denied; native/mobile/compiledclient/download/
  PDFpixels remain unverified. Build.next-annotation-export awaits coordinated
  promotion. Backend expected-basis guard remains proposed in013456Z report.
  Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261112T014150Z.md.

## 2026-11-12T01:45:05Z — annotation schema localization

Shared RU/KK versioned schema labels in task list/detail/create; safe unknown
fallback, KK Latin smeta corrected.2pre-fix failures;1483fullpassed+2skip;lint/
types/isolatedbuild/finalchecks pass;2GET-only synthetic BFF/source-DOM checks+
14HTTP3100 pass. API8001ready HTTP200 **degraded / beat missing** (other checks
ok); ps denied, cause unresolved, no restart. Build awaits promotion/native
acceptance; prior browser denial respected. No services/model/corpus/backend/
labels/scores/original/git/supervisor writes. Fullqueue/humangates remain.
Report20261112T014505Z.md; next runtime beat diagnosis/coordinated acceptance.


## 2026-11-12T01:49:59Z — annotation method labels / runtime heartbeat

Localized method choices and unknown saved method/group labels in RU/KK;
wire filters and saved metrics unchanged.2pre-fixfailures;1485fullpassed+2skip;
lint/types/isolatedbuild pass;2GET-onlysynthetic BFF/source-DOM score checks and
14HTTP3100 pass. Initial API8001degraded/beatmissing recovered to allok without
restart. worker.log shows discarded and successful heartbeats; cause unproven,
ps denied. No servers/backend/models/corpus/labels/scores/original/git/supervisor
writes. Build.next-annotation-method awaits coordinated promotion; native/mobile/
compiledclient/PDFpixels remain unverified after prior denial. Fullqueue/human
gates/21originalsremain;noGOAL_DONE.Report20261112T014959Z.md.

## 20261112T015434Z — score activation guard

Fixed duplicate annotation-score POST before pending render (2pre-fix failures);
synchronous per-task guard, captured filter, release after settlement/error.
4newRU/KKregressions;1489fullpassed+2skip;lint/types/isolatedbuildpass;2GET-only
syntheticBFF/source-DOM score checks+14HTTP3100pass. API8001degraded/beatmissing
twice, other checks ok; no restart/cause claim. No services/models/corpus/backend/
labels/scores/original/git/supervisorwrites. Build awaits promotion; native/mobile/
compiledclient/PDFpixels remain unverified after prior denial. Backend expected-
basis guard/fullqueue/humangates/21originalsremain. Report20261112T015434Z.md;noGOAL_DONE.

## 20261112T015732Z — annotation label-save serialization

Fixed duplicate/conflicting draft/final label POSTs before pending render with
shared synchronous editor guard + captured payload; 8 real pre-fix failures.
10 new regressions;14focused/1499fullpassed+2skip;lint/types/isolatedbuild pass.
2 actual BFF/API synthetic task/assignment/draft flows confirm exactly one save
for rapid clicks;14HTTP3100pass. API8001 HTTP200 degraded/beatmissing, others ok;
cause unresolved, no restart. Build.next-annotation-save-guard awaits promotion;
native/mobile/compiled-client/PDFpixels unverified after prior denial. No servers,
models/backend/corpus/original/raw/frozen/git/supervisor writes. Fullqueue/human
gates/21originals remain;noGOAL_DONE.Report20261112T015732Z.md.

## 20261112T020159Z — annotation assignment serialization

Fixed duplicate/conflicting assignment POSTs before pending render, shared task-
local synchronous guard/captured identity through POST+task refresh.6pre-fix
failures;10focused/1507fullpassed+2skip;lint/types/isolatedbuildpass.2actualBFF/API
synthetic new-task/assignment flows prove one stored A/no B after rapid clicks;
14HTTP3100pass. No uploads/labels/scores/models/corpus/backend/service/original/
git/supervisorwrites. API8001ready HTTP200/allok incl beat; prior intermittent
cause unresolved. Existingdirtyworkpreserved; build awaits coordinated promotion;
native/mobile/compiledclient/PDFpixelsunverifiedafterpriordenial. Fullqueue/human
gates/21originalsremain;noGOAL_DONE.Report20261112T020159Z.md.

## 2026-11-12T02:07:02+00:00 — annotation task creation serialization

Fixed multiple task POSTs before React pending render via synchronous form-local
ref and captured TaskCreate payload through POST+list refresh.6pre-fixfailures;
14focused/1513fullpassed+2skip;lint/types/isolatedbuild/finalchecks pass.
2actualBFF/API RU/KK flows create one synthetic blind task each from three rapid
submits; no uploads/assignments/labels/scores/models/corpusprocessing.14HTTP3100
pass. API8001HTTP200 degraded/beatmissing (other checksok), cause unresolved;
no restart. Build.next-annotation-create-guard awaits promotion; native/mobile/
compiledclient/PDFpixels remain unverified after prior denial. Existing dirty
work preserved;no backend/original/raw/frozen/git/supervisor/server writes.
Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261112T020702Z.md.

## 20261112T021116Z — control-queue liveness diagnosis

Added bounded read-only Redis diagnostic + OPS guidance. Actual shared-worker
runtime has expired queued heartbeats173–233s, beat key absent; heavy tasks
97.761/81.945s.28focusedtests/Ruff/format/mypy/diffcheck pass. API8001HTTP200
but degraded/beatmissing; otherchecksok. No restart during active processing;
next coordinated idle control/heavy split (one beat) + workload proof. No backend/src,
web,models,corpus,labels,original/raw/frozen/git/supervisor writes. Annotation
promotion/native acceptance + backend expected-basis guard/fullqueue/human gates
remain. Report20261112T021116Z.md;noGOAL_DONE.

## 2026-11-12 — Claude: real-corpus reprocess 15 (main @ 73545aa)
171/171 docs reprocessed, 0 failures. Validation run vs reprocess 10:
- errors 7 -> 3 (1 genuine 0.85 KZT mismatch, 2 mass-summary rows); subtotal/sum false errors 0
- number_ambiguous 2274 -> 0 on items (document decimal style + line arithmetic; 173 left on subtotal/total rows only)
- missing_value warning 6297 -> 1854 (+25 doc-level "no such column" info), unparseable 1588 -> 790
- duplicate_code 3388 -> 1228 (now: identical code+desc+qty+price+cost), unknown_unit 1658 -> 1264
- priced item lines +367 vs reprocess 14, no per-document priced regressions
Next (proposed to owner, waiting): data-driven column-role check (qty x price = total over column
permutations), LLM header-role hint only on low confidence/conflict, table-structure model for scans (needs approval).
- 2026-11-12 a8e4585 + d4310a8: money columns re-assigned by row arithmetic (4 tables / 2 docs, hand-verified);
  gapped column-number rows ('1 | 3 4 5 6 | 7 ...') are not items. Errors stay 3 (validation 01a1ce6b).

## 20261112T072440Z — adjudication transaction basis

Closed expected-basis backend race under current owner full-repo authorization.
Required A/B/prior adjudication IDs and shared task/document row lock through
commit; stable409 before status checks. Web retains draft, refetches and requires
explicit review RU/KK, including failed/identical refresh.77unit/14realPGintegration
pass with observed blocking;1521fullweb+2skip before4extra cases/final8targeted;
Ruff/mypy205/lint/types/isolatedbuild pass;2GET-onlyBFF+14HTTP3100 pass.
Final8001allok incl beat without intervention; earlier liveness cause not closed.
No services/models/productionDB/corpus/original/git/supervisor changes; dirtywork
preserved. API+web coordinated promotion/compilednativeacceptance pending; old
clients422 on new API. Fullqueue/humangates/21originals remain;noGOAL_DONE.
Report20261112T072440Z.md.

## 20261112T073514Z — cleared annotation draft values

Prevented falsely successful saves after clearing persisted cells: localized
RU/KK field errors/focus and explicit replacement decision. Successful writes
remain known across stale GET; saved BoQ rows stay locked.6pre-fixfailures;
10newregressions;1535fullwebpassed+2skip;lint/types/isolatedbuild passed.
2actualBFF/API synthetic flows verify unchanged stored ID for blocked blank save
and append-only not_present replacement;14HTTP3100pass;8001allok. No real-corpus
changes, backend/models/services/original/raw/frozen/git/supervisor writes.
Promotion/native/mobile acceptance, worker split/workload proof and fullqueue/
humangates remain. Report `20261112T073514Z.md`; no GOAL_DONE.

## 2026-11-12 12:50 Claude — f0efbde unit-head reclaim; full reprocess 18 running
- Wide centred unit cells ("т конструкций", "задвижка или клапан") lost the first word to the description band; now reclaimed when the joined cell reads as a unit. New units: рулон, упак, кВт·ч, услуга; "X или Y" counted objects -> шт.
- Full 171-doc reprocess (tag 18) running on main@f0efbde. Codex: please do not touch backend/src outside annotation/ until it ends.


## 20261112T074707Z — submitted-assignment stale draft guard

Confirmed changed drafts after submission appended unsubmitted heads and returned
201/submittedtrue while form reopened and scoring retained old submitted values.
Guard under task/document lock now409/noappend; empty/identical retries allowed,
explicit final corrections preserved. RU/KK UI locks/refetches, failedGET shows
rejected draft as unsaved.4truebackendpre-fixfailures/8web;20realPGintegration+
77unitpassed;1551fullwebpassed+2skip;lint/types/mypy205/Ruff/isolatedbuildpass.
4existing-syntheticBFFchecks+14HTTP3100pass;8001allokinclbeat. No services/models/
corpus/productionlabels/original/raw/frozen/git/supervisorwrites;dirtyworkpreserved.
Build.next-annotation-draft-guard awaits coordinatedAPI+webpromotion; native/mobile/
compiledclient/PDFpixelsunverifiedafterpriordenial. Runtime worker split/workload
proof/fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261112T074707Z.md.

## 20261112T075005Z — annotation unsaved-change confirmation

Fixed stale draft-saved notice after evidence deletion/BoQ row addition.
4 pre-fix failures;1555 full web passed+2 skipped;lint/types/isolated build pass.
2 actual BFF/API synthetic draft flows prove stored evidence unchanged until
save, then append-only null replacement;2 GET-only BFF checks+14 HTTP3100 pass.
8001 HTTP200 degraded/beat missing; no service intervention. No corpus/models/
backend/original/raw/frozen/git/supervisor writes or servers. Existing dirty work
preserved. Build .next-annotation-unsaved awaits promotion; native/mobile/
compiled-client/PDF pixels remain unverified after prior denial. Full queue,
worker split/workload proof,human gates/21 originals remain;no GOAL_DONE.
Report20261112T075005Z.md.


## 20261112T075425Z — annotation blank-cell metadata

Fixed false draft-save success when a new blank value cell carried comment/PDF
evidence;localized RU/KK errors/focus preserve input until explicit decision.
6 pre-fix failures;8 new regressions;1563 full web passed+2 skipped;lint/types/
isolated build pass.2 actual BFF/API synthetic draft flows confirm no POST/empty
stored labels before value, then comment+evidence retained;14 HTTP3100 pass.
API8001 all ok incl beat snapshot, prior liveness cause remains open. No servers,
models/backend/corpus/original/raw/frozen/git/supervisor writes;dirty work preserved.
Build.next-annotation-metadata awaits coordinated promotion;native/mobile/compiled
client/PDFpixels unverified after prior denial. Fullqueue/human gates/21 originals
remain;no GOAL_DONE.Report20261112T075425Z.md.


## 20261112T075808Z — incomplete annotation keyboard recovery

Incomplete final submit now focuses first missing contract/BoQ unit; empty BoQ
focuses Add line.6 pre-fix failures;1569 full web passed+2 skipped;lint/types/
isolated build pass.2 GET-only existing-synthetic BFF/source-DOM checks+14HTTP3100
pass;8001 allok snapshot. New compiled-client/native/mobile behavior unverified
following prior browser denial. Build.next-annotation-focus awaits coordinated
promotion; no servers/backend/models/corpus/labels/scores/original/git/supervisor
writes. Existing dirty work preserved. Fullqueue/human gates/21originals/runtime
worker split proof remain; no GOAL_DONE. Report20261112T075808Z.md.


## 20261112T080348Z — annotation unsaved navigation

Added RU/KK confirmation for dirty annotation link departures and native
reload/close protection; includes comments, evidence and new BoQ rows. Failed
writes remain protected; acknowledged POST clears captured snapshot even if GET
fails.4 pre-fix failures;8 final focused passed;1577 full web passed+2 skipped;
lint/types/isolatedbuild passed;2 real GET-only BFF checks+14 HTTP3100 passed;
8001 allok snapshot. SPA Back/Forward/programmatic navigation not intercepted;
native/mobile/compiled-client acceptance remains unverified after prior denial.
Build .next-annotation-navigation awaits coordinated promotion. No servers,
backend/models/corpus/labels/original/raw/frozen/git/supervisor writes; existing
dirtywork preserved. Fullqueue/human gates/21originals/runtime worker isolation
proof remain; noGOAL_DONE. Report20261112T080348Z.md.


## 20261112T080831Z — annotation task tab draft retention

Fixed adjudication draft loss on activated task tabs: lazy visited panels stay
mounted/hidden; task-keyed reset prevents cross-task state transfer.2 pre-fix
failures;1579 full web passed+2 skipped;lint/types/isolated build pass;2 GET-only
synthetic BFF/source-DOM checks+14 HTTP3100 pass;8001 all ok snapshot. Build
.next-annotation-tab-retention awaits coordinated promotion; native/mobile/
compiled-client acceptance remains unverified after prior denial. No servers,
backend/models/corpus/labels/original/raw/frozen/git/supervisor writes; existing
dirtywork preserved. Runtime worker isolation proof/fullqueue/human gates/
21 originals remain; no GOAL_DONE. Report20261112T080831Z.md.


## 20261112T081500Z — adjudication unsaved departure protection

Added shared RU/KK ordinary-link/reload protection for unsaved dispute decisions;
queue-wide guard confirms once across multiple cards/hidden panels. Failed POST
retains protection; acknowledged POST releases even after failed GET.4 pre-fix
failures;299 focused passed;initial full had1existing BoQ timeout during build,
unchanged isolated15pass;final maxWorkers2 full1583pass+2skip. Final lint/types
clean;isolatedbuildpass;2GET-onlysynthetic BFF/source-DOM checks+14HTTP3100pass;
8001allok snapshot. Build.next-annotation-departure awaits coordinated promotion;
native/mobile/compiled-client acceptance remains unverified after prior denial.
SPA Back/Forward/programmatic navigation remains uncovered. No services/servers,
backend/models/corpus/labels/scores/original/raw/frozen/git/supervisor writes;
existingdirtyworkpreserved. Runtime worker isolation proof/fullqueue/human gates/
21 originals remain;noGOAL_DONE. Report 20261112T081500Z.md.


## 20261112T082002Z — adjudication keyboard error recovery

Missing name/value/rationale now focuses the required input; per-card value/
rationale errors have unique aria-describedby links, RU/KK error identity stays
localized.6pre-fix failures;305focused/1589fullpassed+2skip;lint/types/isolatedbuild
pass;2GET-onlysynthetic BFF/source-DOM checks+14HTTP3100pass. API8001HTTP200
**degraded/beatmissing**, other checksok; no intervention/root-cause claim.
Build.next-annotation-adjudication-focus awaits coordinated promotion; prior
native denial respected, compiled/mobile/PDFpixels unverified. No servers,
services/backend/models/corpus/labels/scores/original/raw/frozen/git/supervisor
writes;existingdirtyworkpreserved. Fullqueue/humangates/21originals/runtime worker
isolation proof + SPAhistorydraftprotection remain;noGOAL_DONE.
Report20261112T082002Z.md.


## 20261112T082517Z — shared unsaved-departure consent

Hardened shared hook against duplicate approved prompts under concurrent dirty
mounts (including hidden panels); consent scoped to one MouseEvent.2pre-fix
failures;309focused/1593fullpassed+2skip;lint/types/isolatedbuild passed;
14HTTP3100pass;8001HTTP200degraded/beatmissing. This is a concurrent-mount hook
counterexample, NOT a demonstrated current-route bug (workspace/adjudication
routes separate); SPAhistory protection remains open. Build awaits coordinated
promotion;prior browser denial respected/native/mobile/PDFpixels unverified.
No servers/services/backend/models/corpus/labels/original/raw/frozen/git/
supervisorwrites;dirtyworkpreserved. Runtime worker isolation proof/fullqueue/
humangates/21originalsremain;noGOAL_DONE.Report20261112T082517Z.md.


## 20261112T083124Z — annotation server-error keyboard recovery

Fixed loss of focus after server 422 invalid-label/incomplete-submission: first
recognized cell in reading order is focused after controls unlock; drafts remain.
6 pre-fix failures;1599 full web passed+2 skipped;final lint/types/isolated build
pass.2 actual BFF/API synthetic RU/KK invalid-date flows pass with zero stored
labels; initial smoke assertion key corrected (extra synthetic tasks only).
14 HTTP3100 pass;8001 HTTP200 degraded/beat missing, other checks ok. No services,
backend/models/corpus/original/raw/frozen/git/supervisor writes or servers.
Build .next-annotation-server-focus awaits promotion; native/mobile/compiled-client
acceptance unverified after prior browser denial. Existing dirty work preserved.
Full queue/human gates/21 originals/runtime worker isolation proof/SPA history
protection remain;no GOAL_DONE. Report 20261112T083124Z.md.


## 20261112T083619Z — exact BoQ annotation sample size

Fixed silent sample-size substitution (2.5→2,21→20,blank/0→2) when creating
frozen annotation tasks. Invalid input now blocks POST with RU/KK linked error
and focus; valid settings are sent exactly.12 pre-fix failures;15focused/
1614fullwebpassed+2skip;lint/types/isolatedbuildpass.2actualBFF/API synthetic
flows prove no task before correction and exactly one with sample size3 after;
no assignments/labels/scores/uploads/models/corpus writes.14HTTP3100pass;
8001HTTP200degraded/beatmissing,othersok;no service intervention. Build
.next-annotation-sample-size awaits coordinated promotion;native/mobile/
compiled-client acceptance unverified after prior denial. Existing dirty work
preserved;no backend/original/raw/frozen/git/supervisor/server writes. Fullqueue,
humangates/21originals/runtime worker proof/SPA history protection remain;
noGOAL_DONE.Report 20261112T083619Z.md.


## 20261112T084044Z — real calendar dates in annotation labels

- Reproduced ISO-shaped impossible dates accepted as human annotation labels;
  fixed product write validation for contract_date and DATE: deadlines without
  changing shared/frozen normalisers or existing labels/results.
-12 pre-fix failures;95 focused/2133 full backend unit passed+1 skip+2 subtests;
  21 isolated real-PG annotation integration passed (draft/final/adjudication
  refusals append nothing, real leap dates accepted);Ruff/format/mypy205 pass.
-7 existing RU/KK UI error/focus tests+14 ordinary3100HTTP passed;API8001allok incl
  beat snapshot only. Frontend unchanged; no build/services/models/corpus writes.
  Existing dirty work preserved. Patch awaits coordinated API promotion; native/
  mobile/compiled-client acceptance remains unverified after prior denial.
- Full queue/human gates/21 originals/runtime worker isolation proof/SPA history
  draft protection remain;noGOAL_DONE.Report20261112T084044Z.md.


## 20261112T084617Z — assignment name keyboard recovery

Blank/whitespace annotator names now focus the name field and expose the RU/KK
error through a unique aria-describedby link; editing clears invalid state/link.
2 pre-fix failures;332 focused/1616 full web passed+2 skipped;lint/types/final
types/isolated build pass.2 actual BFF/API source-DOM flows verify zero blank-name
POSTs and exactly one assignment after correction;2 synthetic tasks/assignments,
no labels/gold/scores/model/real-doc writes.14 ordinary3100 HTTP pass;API8001
HTTP200 degraded/beatmissing,othersok. Existing dirty work preserved. Build
.next-annotation-assignment-focus awaits coordinated promotion; no services/
servers/supervisor/git/original/raw/frozen changes. Native/mobile/compiled-client
acceptance unverified after prior denial;SPA history protection/runtime worker
proof/fullqueue/humangates/21 originals remain. No GOAL_DONE.
Report:codex_reports/20261112T084617Z.md.


## 20261112T085300Z — adjudication 422 value recovery

Fixed adjudication 422 value recovery: RU/KK field errors, aria-describedby
and focus after pending controls unlock; edits clear stale server error while
preserving value/rationale.4 genuine pre-fix failures;1620 full web passed+2skip;
final lint/types/isolated build pass.2 real BFF/API synthetic single-annotator
flows return invalid-date422, retain exactly the original14 submitted label IDs,
no adjudications/scores.2 existing-source GET-only checks+14 HTTP3100 pass.
API8001 HTTP200 degraded/beatmissing, other checksok; no service intervention.
Build.next-annotation-adjudication-value awaits coordinated promotion; native/
mobile/compiled-client acceptance unverified after prior denial. Existing dirty
work preserved; no backend/services/models/real-corpus/original/raw/frozen/git/
supervisor writes. Fullqueue/humangates/21originals/runtime worker proof/SPA
history protection remain;noGOAL_DONE. Report20261112T085300Z.md.


## 20261112T085741Z — task-creation departure protection

Fixed unguarded task-creation drafts: RU/KK link/reload protection includes name,
document selection and frozen settings; failed POST stays protected, successful
POST releases despite failed list GET; retained settings become clean baseline.
2 pre-fix failures;338 focused passed;1622 full web passed+2skip before2 additional
failed-GET tests;final4 targeted passed;final lint/types/isolated build passed.
2 real BFF/API source-DOM flows create exactly2 synthetic tasks, no labels/scores;
14 ordinary3100HTTP pass. API8001HTTP200degraded/beatmissing,othersok;nointervention.
Build.next-annotation-create-departure awaits promotion;native/mobile/compiled-
client acceptance unverified after prior denial;SPA history protection remains.
Existingdirtyworkpreserved;no services/models/backend/corpus/original/raw/frozen/
git/supervisorwrites. Fullqueue/humangates/21originals/runtime worker proof remain;
noGOAL_DONE.Report20261112T085741Z.md.


## 20261112T090223Z — task-creation required-field recovery

Fixed missing keyboard/error associations for task name and document selection.
RU/KK focus goes to name, first usable checkbox, or empty/disabled-only document
fieldset; linked errors clear on correction, drafts retained.4 pre-fix failures;
1628 full web passed+2 skipped;lint/types/final lint+types/isolated build passed.
2 real BFF/API source-DOM RU/KK flows verify zero POST before correction then
exactly one task per flow despite rapid submits;14 ordinary3100 HTTP checks pass.
API8001 HTTP200 degraded/beat missing, other checks ok; no service intervention.
Build .next-annotation-create-focus awaits coordinated promotion. Existing dirty
work preserved;no servers/backend/models/corpus/labels/scores/original/raw/frozen/
git/supervisor writes. Native/mobile/compiled-client acceptance remains unverified
following prior browser denial;SPA history protection/runtime worker isolation
proof/fullqueue/human gates/21 originals remain;no GOAL_DONE.
Report:codex_reports/20261112T090223Z.md.


## 20261112T090845Z — bounded SPA history draft protection

Added shared feature-detected Navigation API guard for cancellable same-document
Back/Forward traversals changing path/query; one prompt per event across dirty
panels, cleanup on save/unmount.2 pre-fix failures;351 focused/1635 full web
passed+2 skipped;final9 hook tests pass;lint/types/final lint+types/isolated build
pass.2 GET-only real BFF/source-DOM RU/KK draft checks+14 ordinary3100HTTP pass.
API8001HTTP200degraded/beatmissing,other checksok;no intervention. Native/mobile/
compiled-client behavior remains unverified after prior browser denial. Browsers
without Navigation API/non-cancellable traversals/router push-replace remain
uncovered;not complete history-protection closure. Build.next-annotation-history
awaits coordinated promotion. Pre-existing dirty work preserved;no services/
servers/backend/models/corpus/labels/original/raw/frozen/git/supervisor changes.
Runtime worker proof/fullqueue/human gates/21 originals remain;noGOAL_DONE.
Report:codex_reports/20261112T090845Z.md.

## 2026-11-12 Claude — visual table QA results
- main@36ed987: АВС "ИСХОДНЫЕ ДАННЫЕ" listings skipped (453 pages); low-confidence tables need units or arithmetic (worker counts, emissions, chapter summaries, station sheets out); carried borderless table stops at another table's column-number row. Corpus probe: ~2.9k junk item rows removed, no priced row lost.
- NOT merged: branch fix/filled-rulings (Word exports draw borders as thin filled rects). Fixes column drift on e.g. 01a1cb2e p36 and wrapped descriptions on 01a1cb28 p105, but net -640 reconciling rows (01a1cb1c -627, 01a1cb21 -217). Needs a page-level arbitration that does not break ABC continuation chains.
- NOT merged: agent branch worktree-agent-a1cc3d7df7fd54512 (raster ruling detector for OCR tables): no measurable effect, OCR table path yields almost no rows on this corpus.

## 2026-11-12 17:50 Claude — validation noise + ruling snap
- bde1214: boq.total_missing on a quantity-only statement no longer says "sum 0,00".
- (uncommitted, measuring) duplicate_code: totals and row-number restarts close a block; only
  copied rows (adjacent or same neighbours) are reported. Corpus: 1228 -> 512.
- (uncommitted, measuring) borderless column cuts snap onto vertical borders (stroked lines or thin
  filled bars) between column-number centres: fixes "грузоподъёмностью 10" -> unit "10 маш.-ч".


## 2026-11-12 14:16 UTC — Codex concurrent adjudication draft retention
- Successful queue refresh retains externally removed dirty dispute cards locally;
  RU/KK notice, stale-send fence and confirmed discard. Clean/own-saved cards clear
  normally; reappearing changed A/B require basis review.
- 2 pre-fix failures;355 focused/1639 full web passed+2 skipped;final4 targeted;
  lint/types/final isolated build passed;actual BFF/API RU/KK concurrency checks
  passed;14 ordinary3100HTTP checks passed. No production promotion or native claim.
- Existing backend work preserved;no services/models/corpus/original/raw/frozen/
  git/supervisor mutations. Evidence:codex_reports/20261112T141628Z.md.


## 20261112T142830Z — annotation protocol error localization

Removed English server detail/message from annotation failures;RU/KK messages
for evidence/schema/row errors, safe unknown fallback and structured field/row
summary. Shared Problem errors now includes annotation entries; generic renderer
handles missing loc.16 pre-fix failures;1659 fullweb passed+2skip;36 final focused;
final lint/types/isolatedbuild passed.2 actual BFF/API synthetic refusals passed
with zero labels appended;14 HTTP3100 passed.API8001degraded/beatmissing. No
servers/backend/models/corpus/original/raw/frozen/git/supervisor changes;existing
dirty work preserved.Build.next-annotation-errors awaits coordinated promotion;
native/mobile/compiled-client acceptance,heartbeat diagnosis,fullqueue/human gates/
21originals remain.No GOAL_DONE.Report:codex_reports/20261112T142830Z.md.


## 20261112T143918Z — saved-score read recovery

Fixed confirmed score disappearing after failed follow-up GET. Cached persisted
result stays visible with RU/KK stale-list notice and GET-only retry;401/403/404
hide it and fence Compute until successful read, including across later503.
8 pre-fix failures;8focused/1671fullwebpassed+2skip;lint/types/final lint+types/
isolatedbuildpassed;4 realBFF/API GET-only synthetic source-DOM checks+14HTTP3100
passed. No new tasks/labels/scores/corpus writes. API8001degraded/beatmissing;
no intervention/root-cause claim. Build.next-annotation-score-recovery awaits
coordinatedpromotion;native/mobile/compiled-client acceptance still unverified
following prior denial. Existingdirtyworkpreserved;no backend/services/servers/
models/original/raw/frozen/git/supervisorchanges. Fullqueue/humangates/21originals/
worker runtime proof/heartbeat diagnosis remain;noGOAL_DONE.
Report:codex_reports/20261112T143918Z.md.


## 20261112T144252Z — local control starvation diagnosis

Live control depth106/expired heartbeat offsets1646–1706s/beat missing;
worker log serial heavy tasks127–148s and expired control consumption. After
heavy work drained, queue0/beatTTL139/allok without intervention; registration
shows1shared/0dedicatedcontrol. Extended read-only diagnostic with bounded
4SCAN/32GET topology counts, privacy/expiry/truncation tests.32focusedpassed;
repositoryRuff/mypy206pass;14ordinary3100HTTPpass. No backend/src/UI/services/
models/corpus/original/raw/frozen/git/supervisor changes;dirtywork preserved.
Evidence var/liveness-topology-*;report20261112T144252Z.md. Incident linked to
shared-worker delay; runtime split/workload proof still pending. Pending
annotationpromotion/nativeacceptance/fullqueue/humangates/21originals remain.
No GOAL_DONE.


## 20261112T144825Z — late calculation cannot clear read refusal

Fixed late POST/score cache writes reviving snapshots after401/403/404, including
503 retry and refusal-before-React-render race.14 new RU/KK regressions pass;
1685 full web passed+2 skipped;lint/types/final isolated build pass.6 actual
BFF/API GET-only source-DOM checks pass (pending POST deliberately simulated;
no new scores/labels/tasks).14 ordinary3100 HTTP checks pass;8001 readiness allok
inclbeat, snapshot only. Build.next-annotation-late-score awaits coordinated
promotion. No servers/services/models/backend/corpus/original/raw/frozen/git/
supervisor changes;pre-existing dirty work preserved. Native/mobile/compiled-
client acceptance remains unverified after prior browser denial. Fullqueue/
humangates/21 originals/worker-isolation runtime proof remain;noGOAL_DONE.
Report:codex_reports/20261112T144825Z.md.


## 20261112T152618Z — rejected evidence page recovery

Fixed evidence text/same-page box edits hiding an evidence-page rejection.
Per-cell error now remembers the page from the refused POST; only changing the
page/removing evidence clears it.4 pre-fix failures;428 focused/1731 full web
passed+2 skipped;lint/types/isolated build pass.2 real BFF3100/API8001 synthetic
RU/KK flows passed:2tasks/2assignments,zero stored labels/scores/models/uploads.
14 ordinary3100HTTP pass;8001 readiness200/allok snapshot. Build
.next-annotation-evidence-page awaits coordinated promotion;native/mobile/
compiled-client/PDF pixels remain unverified following prior browser refusal.
Existing dirty work preserved;no backend/services/servers/corpus/original/raw/
frozen/git/supervisor mutations. Full queue,human gates,21 originals and worker
isolation runtime proof remain;noGOAL_DONE. Evidence directory:
var/annotation-evidence-page-recovery/. Report:codex_reports/20261112T152618Z.md.


## 20261112T153348Z — large BoQ annotation saves

Fixed286rows/2002labels exceeding API2000-label request bound. Sequential
portions and immediate acknowledged-unit tracking preserve partial writes;
RU/KK partial-save notice, dirty draft, errors/focus and row locks survive refusal.
1740fullweb+2skip;lint/types/isolatedbuild;1actual synthetic BFF/API flow and
14ordinary3100HTTP passed;8001allok snapshot. Created1synthetic task/assignment
and4002artificial labels (draft/submitted copies),zero scores/uploads/models.
Build.next-annotation-batches awaits promotion;native/mobile/compiled-client
acceptance remains unverified. Report20261112T153348Z.md. No backend/services/
real-corpus/original/raw/frozen/git/supervisor changes;dirty work preserved.
Fullqueue/human gates/21originals/worker runtime proof remain;noGOAL_DONE.


## 20261112T153857Z — large annotation finalization response

Fixed client RangeError after successful large final submission: accumulated
server draft heads exceeded JS spread-argument limit. Iterative response append;
new150000-entry in-memory stress regression fails before/passes after.8focused;
1741fullwebpassed+2skip;lint/types/isolatedbuildpass;14ordinary3100HTTPpass;
8001readiness200/allok snapshot. Zero new tasks/labels/scores/uploads/models.
Build.next-annotation-response awaits coordinatedpromotion;native/mobile/
compiled-client/PDF acceptance remains unverified following prior browser denial.
Existing dirty work preserved;no backend/services/servers/corpus/original/raw/
frozen/git/supervisor mutations. Fullqueue/humangates/21originals/worker-isolation
runtime proof remain;noGOAL_DONE.Report:codex_reports/20261112T153857Z.md.


## 20261112T154537Z — partially persisted annotation baseline

Fixed unsaved-departure guard comparing with the pre-save snapshot after partial
batch success. Each acknowledged portion now advances only its cells/line keys;
reverted edits stay protected and exact persisted values become clean.2 pre-fix
failures;4largeform/1743fullweb+2skip;lint/types/isolatedbuildpass;actual synthetic
BFF/API RU/KK source-DOM flow passed twice after correcting smoke ordering.
Total1synthetic task/assignment,2006artificial draft labels,zero scores/uploads/
models.14ordinary3100HTTPpass;8001allok snapshot. Build
.next-annotation-partial-baseline awaits promotion;native/mobile/compiled-client/
PDFacceptance remains unverified after prior denial. Existingdirtyworkpreserved;
no backend/services/servers/corpus/original/raw/frozen/git/supervisor changes.
Fullqueue/humangates/21originals/worker-runtime proof remain;noGOAL_DONE.
Report:codex_reports/20261112T154537Z.md.


## 20261113T050131Z — partial annotation save cache recovery

Partial-save failure now invalidates cached form without overwriting current
rejected edits. Reopened workspace waits for fresh heads; failed GET has retry.
2pre-fix failures; invalidation-only approach also failed reopening, then fixed.
1745fullwebpassed+2skip before equivalent final gate-release refinement;
final6focusedpassed in11.61s after1prior timeout;lint/types/isolatedbuildpass.
Actual synthetic BFF/API RU/KK flow passed before final refinement: reused task,
2appended artificial drafts/4POSTs,zero scores/uploads/models.14ordinary3100HTTP
pass. Earlier8001ready200allok;latest503database/redis/qdrant unavailable,
storageok;no intervention/root-cause claim. Build.next-annotation-partial-cache
awaits promotion;native/mobile/compiled-client/PDFacceptance remains unverified.
No services/servers/backend/models/corpus/original/raw/frozen/git/supervisor
changes;dirtyworkpreserved. Fullqueue/humangates/21originals/worker-runtimeproof
remain;noGOAL_DONE. Next:read-only dependency503diagnosis. Report:20261113T050131Z.md.


## 20261113T052007Z — uncertain adjudication publication

Fixed lost adjudication responses leaving live disputes/agreement/progress fresh
in cache despite a possible committed decision. Shared uncertainty classifier,
RU/KK persistent notice and GET-only publication refresh; dirty values/rationale
survive removed disputes and failed reads; no automatic POST replay or false
success. Definite422 stays distinct; confirmed retry clears uncertainty.
6pre-fix failures;14new regressions;1783fullwebpassed+2skip;lint/types/isolated
buildpass;14ordinary3100HTTPpass.API8001still503database/redis/qdrant unavailable,
storageok. Prior Docker manual-pause diagnosis remains;no service intervention.
Build.next-annotation-adjudication-loss awaits coordinated promotion; native/
mobile/PDF/compiled-client acceptance remains open after prior browser refusal.
No new actual tasks/labels/scores/uploads/models;no backend/services/servers/
real-corpus/original/raw/frozen/git/supervisor changes;existingdirtyworkpreserved.
Fullqueue/humangates/21originals/worker-runtimeproofremain;noGOAL_DONE.
Report:codex_reports/20261113T052007Z.md;evidence var/annotation-adjudication-response-loss/.


## 20261113T052411Z — uncertain score publication

Fixed possibly committed score remaining hidden after lost POST response.
Task-scoped GET refresh + RU/KK persistent uncertainty notice; no auto POST
replay/fabricated score; read-refusal fences preserved, definite422 distinct.
10pre-fix failures;34focused/1797fullwebpassed+2skip;lint/types/isolatedbuild
and14ordinary3100HTTP pass. API8001still503dependenciesunavailable,storageok;
prior Docker manual-pause diagnosis;no intervention or actual API writes.
Build.next-annotation-score-loss awaits coordinatedpromotion;native/mobile/PDF/
compiled-client acceptance open. Existingdirtyworkpreserved;no backend/services/
servers/models/corpus/original/raw/frozen/git/supervisorchanges. Fullqueue/human
gates/21originals/worker-runtimeproof remain;noGOAL_DONE.
Report:codex_reports/20261113T052411Z.md;evidence var/annotation-score-response-loss/.


## 20261113T052817Z — uncertain task creation

Lost creation responses now refresh task lists and show a persistent RU/KK
possible-duplicate warning + GET-only Refresh. Draft/departure guard retained;
no auto POST replay/inferred task identity.12pre-fix failures;20focused and
1811fullwebpassed+2skip;lint/types/isolatedbuild and14ordinary3100HTTP passed.
API8001still503dependenciesunavailable,storageok;no intervention/APIwrites.
Build.next-annotation-create-loss awaits coordinatedpromotion;native/mobile/PDF/
compiled-client/freshAPI acceptance open. Existingdirtyworkpreserved;no backend/
services/servers/models/corpus/original/raw/frozen/git/supervisor changes.
Fullqueue/humangates/21originals/worker-runtimeproofremain;noGOAL_DONE.
Report:codex_reports/20261113T052817Z.md;evidence var/annotation-create-response-loss/.


## 20261113T063004Z — A07 bounded local image protocol (partial)

Added actual bounded rotated PDF-region rendering and versioned numeric-loopback
vision adapter through extraction-purpose ledger. No proxy/redirect/schema retry
or hosted image-cost approximation. Scoped independent read-only review found
tiny-region underflow/native errors;2pre-fix failures reproduced and fixed;thin-page
regression added.107focused tests passed;Ruff/format400files,mypy207src,arch passed.
No model execution/quality metrics/product job wiring; A07 stayspartial. API8001
503database/Redis/Qdrant unavailable,storageok;3100research200. No APIwrites,services,
models,web/promotion,corpus/original/raw/frozen/git/supervisor changes;dirtywork
preserved. Native/runtime/worker/fullqueue/human gates/21originals remain;noGOAL_DONE.
Report:codex_reports/20261113T063004Z.md; evidence:var/local-vision-protocol/.


## 20261113T064902Z — A07 verified vision attempt reads (partial)

No real-corpus collection/reprocessing/writes. Added bounded immutable-attempt
reader with trusted hash/size/namespace checks and raw-answer revalidation against
fresh prepared source/geometry/fields/config.46newsyntheticcases;319focusedpassed;
Ruff/format/mypy/architecture passed. No model execution or accuracy result; ledger/
transactional publication and opt-in invocation remain. API8001still503dependencies
unavailable,storageok;3100research200 snapshot. No services/buildpromotion/native
acceptance. Fullqueue/human/runtime/21originals gates remain;noGOAL_DONE.
Report:codex_reports/20261113T064902Z.md.
