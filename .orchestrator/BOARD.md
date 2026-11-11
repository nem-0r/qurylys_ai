# Orchestrator board
Statuses: todo | doing | review | done | blocked. Owner: codex | sonnet:<agent> | haiku:<agent> | opus:main.
Every task is done only when its acceptance check was RUN and passed (record evidence).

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
