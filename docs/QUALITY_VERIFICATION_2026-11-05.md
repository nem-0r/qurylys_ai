# Quality verification — 2026-11-05

Status: the current local application and its core synthetic workflows pass the checks below.
Full production and thesis readiness are **not established**. Test counts demonstrate the
executed scope, not exhaustive coverage of every function or proof of real-document accuracy.
No commit, push, model download, hosted call or private-document transmission was performed.

## Accuracy changes

- Monetary parsing validates thousands groups before removing separators. Examples formerly
  changed into different amounts (`1,2,3` → `123`, `12 34` → `1234`) are rejected. Existing RU/KK
  decimal/grouping surfaces and wrapped thousands groups remain supported.
- Research normalization1.3.0 retains every decimal digit independently of ambient precision.
  Incorrect predictions such as `1160000.0000000000000000000001` no longer score equal to
  `1160000`. Malformed grouping does not earn false credit. Source/normalization/scoring hashes
  change for new configurations; existing frozen configurations/raw outputs/results stay intact.
- Validation version `validation-2` uses exact sums, products and differences through production
  BoQ totals, tolerances, VAT variants and document comparison. Rational division rounds only
  once to cents. Work is bounded to4096digits and never changes the global Decimal context.
- Working-day durations count Monday–Friday correctly, excluding the start day. Holidays and
  jurisdiction-specific working Saturdays are not inferred. Invalid durations are rejected.
- LLM party identities distinguish legal forms: ТОО «Строй» and АО «Строй» are different;
  equivalent RU/KK forms still match. Correct parties are no longer discarded as a role swap.
- Assistant numeric grounding preserves signs and exact digits. An answer reversing a tool's
  negative difference is rejected; dates/ranges/citations retain their existing token semantics.
  `verified` remains a numeric support check, not proof of every semantic claim.

## Executed checks

| Area | Actual evidence | Scope / limitation |
|---|---|---|
| Backend unit | `var/accuracy-final-unit.log`:1226 passed,1 skipped,269 deselected | Default suite excludes integration and real-model markers. |
| Backend integration | `var/accuracy-final-integration.log`:267 passed,1229 deselected | Actual local PostgreSQL/Redis/Qdrant; synthetic fixtures. Includes project/upload, processing/retry/recovery, reviews, validation concurrency, chat, indexing/research and migrations. |
| Static checks | `var/accuracy-final-{ruff,mypy,architecture}.log` | Ruff clean; mypy163 source files; architecture1333 imports with8 documented exceptions/1 known cycle. Diff check clean. |
| Focused numeric scoring | `var/accuracy-scoring-tests.log`:187 passed | Includes actual false-correct scoring regressions under multiple Decimal precisions. Overlaps full unit suite. |
| Focused extraction | `var/accuracy-number-tests.log`:174 passed | Valid monetary surfaces and malformed-grouping rejection; overlaps full suite. |
| Scoped agent checks |78 validation tests and87 party/grounding/runner tests passed | Overlap full unit results; do not sum these as independent totals. Original financial counterexamples gave10 failures / 2 passes before fixes. |
| Frontend source gates | `web/.smoke/readiness-final-{lint,types,tests,build}.log` |829 tests plus lint/types/build; no frontend source changed in this accuracy batch. Tested `.next-readiness` build now serves3100. |
| Main browser | `web/.smoke/accuracy-main-ui.log` and `accuracy-20261105-main/` | Real API/BFF, persisted project, KK titles/dark UI, search,390 px layout, no page errors. |
| Main HTTP | `web/.smoke/accuracy-main-http-3100.log` |14 HTTP page/asset/404 checks on3100. The earlier unsuffixed log used the wrong test env variable; it is not passing evidence. |
| Live upload/review/validation | `web/.smoke/accuracy-live-workflow.log` and associated screenshots/evidence.json | Real synthetic upload → worker pipeline → exact1250000.00 → PDF evidence → UIapproval → completed validation-2 containing current extraction and review-sequence manifest. |
| Migration | Actual `alembic current`:0010(head), `alembic check`:no operations | Does not establish large-table maintenance-window safety. |
| Local backup/restore | `var/readiness-{backup,restore}-drill.log`, `readiness-restore-integrity-verified.log` |83 rows / 33 tables/head0010/0 invalid constraints; all58 originals present at backup verified asuid10001. Qdrant copies green (norms4632/project_docs59points). Owned scratch DB/volume/collections removed. Earlier non-verified integrity log misclassified BusyBox missing-file messages; verified log is authoritative. |

## Real installed model diagnostics

Local Ollama only, existing `qwen3:4b-instruct-2507-q4_K_M`, no download/hosted spend.
Result files and source/model provenance are retained in `var/accuracy-model-*-20261105-v1*`.
The model was unloaded afterwards. These are small existing synthetic development diagnostics,
not an untouched confirmatory holdout, thesis experiment, or paired estimate of the code changes.

- Extraction:12 documents / 84 field units,80 correct filled fields,1 correct null,3 wrong filled values.
  All3 wrong values were unlocated:2 wrong month values and1 inferred currency not stated in text.
  No wrong filled value had a source bbox on this set. Six filled values in total were unlocated;
  absence of a bbox remains material review information. Mean call latency 11.623 s, max 38.247 s.
- Tool use:17 cases; exact expected tool-set match11/13 routing cases;10/10 checked expected-tool
  arguments valid;4/4 synthetic injection cases exercised and passed this harness. One numeric
  response was flagged ungrounded; the runner replaces such responses and marks verified=false.
  Two routing misses remain (source-evidence request and unsupported/empty request). Mean 9.02 s,
  max 34.28 s. This does not establish general prompt-injection resistance or all-answer correctness.

## Remaining acceptance boundaries

- 21 historical original PDFs remain absent. Four exact originals were recovered earlier. A further
  search of project-specific temporary directories found63 PDFs of matching sizes but no matching
  SHA256. Never regenerate different bytes or delete history to make this check pass. The final
  current integrity inventory is `var/accuracy-original-integrity-final.json`.
- Production deployment/remote CI/representative backup and migration rehearsal on the intended
  server remain unverified. This 8 GiB laptop runs the dev combined worker; production separation
  and 16 GiB budget are tested/documented configuration, not a deployed capacity measurement.
- Qdrant client 1.20 / server 1.15.4 compatibility warning remains visible; tested operations pass.
- Real reusable documents, named independent annotators/adjudicator, methodological approval,
  preregistration and final real-model experiments remain human/data gates. PaddleOCR/VLM/heavy
  downloads and hosted spending require their existing explicit approvals.
- Do not report full project/thesis completion while these requirements lack evidence. Current
  model quality requires human review; the observed routing and unlocated-value errors remain.

A final source consistency check identified an open prompt/harness issue: the evidence-tool
examples use `contract_amount`, while the production contract extractor publishes
`total_amount`. Existing tool fixtures also use the former name. Correcting this mismatch
and checking the affected evidence-routing flow remains a concrete technical follow-up;
the17-case metric above must not be read as proof that production field names were covered.

Latest follow-up: the field-name mismatch and two missing MVP integrations (stage status and Research Lab downloads) are now closed. See [completion audit](COMPLETION_AUDIT_2026-11-05.md) for newer1238backendunit/270integration/845frontend results and actual browser acceptance. Earlier measurements above remain historical evidence, not a claim that the older snapshot included these later features.
