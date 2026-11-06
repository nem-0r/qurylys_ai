# Completion audit — 2026-11-05

The core local MVP code and its identified missing integrations are now implemented and
verified. This is not a claim of full production deployment or completed research evidence.
The audit compared the current source with BOARD, DOC_REVIEW_BACKLOG, PRD and PRODUCT_BRIEF;
old task-board entries were not treated as proof of missing code.

## Missing integrations closed

1. **Per-stage processing status (PRD F03).** Job responses now include the latest attempt
   number and persisted stage status/duration. API reads bind timing and stage facts to the
   same observed attempt using three batched queries. UI presents them in RU/KK, opens
   details for partial completion, and treats absent stage data as unknown. Raw exception
   detail is not exposed. Existing job fields remain available.
2. **Research Lab result downloads (PRD F09 / PRODUCT_BRIEF scenario 5).** The UI downloads
   registered CSV and JSON from authenticated API endpoints. The requested analysis ID
   must belong to the run and pins the displayed snapshot. CSV bytes match recorded SHA256;
   JSON contains verified persisted result rows or sanitized DB provenance. Reads are
   allowlisted, confined, bounded to 64 MiB / 100000 parsed rows and reject non-regular files,
   escaping symlinks, malformed receipts and missing/modified artifacts. Downloads do not
   create analyses, runs, ledger entries or model calls. Legacy unhashed disk JSON is not served.
3. **Assistant production field names.** Prompt/tool examples and diagnostic fixtures now
   use `total_amount`, matching the production extractor. Prompt version is assistant-v4,
   case data version2. A regression checks fixture names against the real extractor's field
   set. Earlier benchmark files remain unchanged and the revised cases are labelled as
   diagnostics, not an untouched holdout.

Two implementation agents handled separate integration areas; a third independent read-only
review found no actionable correctness/data-safety issue in the final changes. ECC verification
workflow and project agent instructions were consulted; Claude hooks were not claimed to run
automatically inside Codex.

## Actual final evidence

| Check | Result | Artifact |
|---|---|---|
| Backend default suite |1238 passed,1 skipped,272 deselected | `var/completion-final-unit.log` |
| Backend integration |270 passed,1241 deselected | `var/completion-final-integration.log` |
| Ruff / mypy / architecture |clean;163 source files;1339 imports with8 documented exceptions/1 known cycle | `var/completion-final-{ruff,mypy,architecture}.log` |
| Frontend suite |845 passed / 56 files | `web/.smoke/completion-final-tests.log` |
| Frontend lint / types / production build |passed | `web/.smoke/completion-final-{lint,types,build}.log` |
| Main application integration smoke |passed, actual 3100/8001 | `web/.smoke/completion-integrations-ui-final.log` |
| Browser artifacts |RU/KK stage UI,390 px layout, actual CSV+JSON downloads matching saved analysis | `web/.smoke/completion-integrations/` |
| Field-name focused tests |82 passed | `var/completion-agent-field-tests.log` |
| Real local model source-flow diagnostic |all 3 answers cited expected document/page/bbox without warnings | `var/completion-evidence-model-v4.json` and `.meta.json` |

The last diagnostic's strict exact-tool-set score remains 0/3: Qwen used
`get_extracted_fields`, which already returns the required source details, rather than the
single tool expected by the harness. Correct source-backed answers and exact tool choice
are separate observations. No metric was changed to conceal that result. This small observed
diagnostic is not evidence of general model accuracy or a causal before/after improvement.

The real-DB export lifecycle regression downloads every registered CSV, compares JSON with
stored analysis rows and verifies unchanged run/analysis/call/ledger counts. Stage regressions
include a real worker pipeline partial outcome, latest-attempt isolation, constant query count
and rejection of private exception text. Focused results overlap the full suites above.

## Current ordinary runtime

- Frontend 3100 serves the verified `.next-completion` build (PID34441, session74318).
- API 8001 runs the final source and compatible Qdrant client (PID36359, session43700).
- Worker 36363/session86363 is the intended local combined-queue worker/beat. Production
  has a separate research consumer in configuration; this dev host is not that deployment.
- Health readiness returns200. The BFF supplies credentials only on the server. No 8002/3120
  previews or extra implementation supervisors remain. The installed Qwen model is unloaded.

## Remaining requirements outside verified local MVP code

- 21 historical original PDFs are still absent;63 present originals match their database hashes
  and sizes (84 document rows after the earlier synthetic smoke). Four exact originals were
  recovered previously. Additional project-temp searches found no matching bytes. Recovery
  requires the exact source/backup; do not regenerate different bytes or delete audit records.
- Real reusable data, named independent annotators/adjudicator, methodology approvals,
  preregistration and final experiments remain research gates. No gold labels or results were
  fabricated. VLM/PaddleOCR/heavy model downloads and hosted spending retain their explicit gates.
- Production deployment, remote CI and representative target-server acceptance remain unverified.
  Local backup/restore and migration checks are documented in the separate quality report.
- The small installed model still has measured routing/unlocated-value limitations. The UI,
  source evidence, deterministic arithmetic and human review remain necessary product features.
- Qdrant compatibility follow-up is closed: client1.15.1 is pinned with server1.15.4; no server data migration/image update. Portalocker3.2.0 is the client dependency; the lockfile also records the Windows-only pywin32 marker. No model/heavy dependency was downloaded.

No commit/push/destructive git operation was performed. Existing dirty work, frozen research
configurations, immutable originals/raw outputs and append-only history were preserved.

## Final dependency compatibility follow-up

The original final suite above ran before the client pin. After aligning qdrant-client1.15.1
with server1.15.4, the complete1238unit tests and mypy163files passed again, as did all30
integration tests that reference Qdrant (retrieval, indexing/recovery/dispatch and agent chat).
See `var/completion-compatible-{unit,mypy,integration}.log`. The same verified frontend build
was retained. `uv sync --frozen --dry-run` reports no changes; ordinary API/worker were drained
and restarted. Current readiness and exact versions are in
`var/completion-compatible-ready.json`; no incompatibility warnings occur in the new logs.
The270-test integration result is the earlier whole-source run, not falsely relabelled as a
second full run after the package change. Browser/HTTP checks after the pin are recorded in
`web/.smoke/completion-compatible-{ui,http}.log`.

Owner explanation and exercise (Russian):
[walkthrough](../.orchestrator/codex_reports/OWNER_WALKTHROUGH_20261105.md).

## Cross-provider review follow-up (2026-11-06)

- Seal/signature presence detection is wired into package inspection behind
  `QURYLYS_PACKAGE_PRESENCE_ENABLED` (default **off**, experimental). When on, each document
  gets `presence.seal` / `presence.signature` of `unknown|candidates` plus candidate regions for
  a human to look at. It never asserts authenticity, validity or absence (`unknown` is not
  "missing"). Covered by an API end-to-end test; the earlier "not called in production" gap is
  closed, but the detector is still only a synthetic-shape experiment, not a quality benchmark.
- Storage capacity uses a cached usage counter (TTL `QURYLYS_STORAGE_USAGE_TTL_S`, no tree walk
  under the staging lock or per readiness hit); readiness probes `tmp/` only, no `mkdir`, ~10 s cache.
- Rejected-upload audit rows are bucketed per (project, reason, minute); repeats are counted by
  `qurylys_upload_rejections_total`, not stored. Validation retries a stale snapshot twice, then
  records error code `stale_inputs`. Package inspection has a total deadline
  (`QURYLYS_PACKAGE_INSPECTION_DEADLINE_S`, default 90 s); unreached documents are reported as
  `not_checked / deadline_exceeded` (partial result). Migration 0014 adds the publication counter.
