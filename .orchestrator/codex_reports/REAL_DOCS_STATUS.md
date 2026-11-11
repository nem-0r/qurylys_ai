# Public-document product test — progress (append only)

## 2026-11-06T14:01:00Z — collection started

- Read current checkpoint, full task queue, project rules and latest Claude message. Existing supervisor/original recovery findings are already closed in the checkpoint; not reopened.
- `var/real_docs/` initially empty. API8001 health responds200. No model calls, downloads of weights, server restarts or backend fixes.
- `www.gov.kz/robots.txt` explicitly disallows `/uploads/`; excluded all its document downloads. `satypalu.gov.kz` and `procurement.gov.kz` certificate verification fails locally; no TLS bypass.
- `goszakup.gov.kz` redirects to `old.goszakup.gov.kz`; the latter robots permits public cards, disallows `/upload/`, specifies5-second crawl delay. Will observe5seconds. Public card links point at `v3bl.goszakup.gov.kz/files/download_file/`; that host robots returns404. Public construction registry accessible without authentication. Reuse terms not stated on inspected card/footer; reuse rights remain unresolved.
- `zakup.sk.kz/robots.txt` returns the SPA HTML, not a robots policy. Public indexed download candidates being checked; no authentication/captcha bypass.
- Scoped source discovery and read-only API metrics script delegated. Root alone downloads procurement hosts and will upload sequentially. Real originals/provenance stay in gitignored `var/real_docs/`; reports will contain only aggregate metrics, ids, field names and safe categories.
- Local research pilot left undisturbed. No Ollama calls planned for initial deterministic product test.

## 2026-11-06T14:09:36.024385+00:00 — first actual outcomes

- 55 construction-keyword-confirmed public works contracts collected from Goszakup; estimate collection continues on Samruk/ecoportal and newly discovered MEKS public attachments. SHA256 dedup active; all originals remain local/immutable. Some indexed technical specs merely mention estimates; exclude these from actual BoQ coverage and report separate distractors. Classification is a local heading/layout heuristic, not independent gold.
- One local project created with allow_hosted_llm=false. Uploads/polls sequential, default rule-only; no Ollama/hosted calls. First contract all4stages succeeded.
- R0005 (202pages) PARTIALLY_COMPLETED: existing stage record confirms tables page limit (MAX_TABLE_PAGES=200), not parser crash. Other stages succeeded. Need structured limit/incomplete-coverage reason in API/UI; do not simply remove cap or mark complete.
- R002cfd7e10cb07e4 (6pages) and R7100f1e572577b25 fail: existing attempt says unexpected DataError, no stage records survive persistence rollback. Read-only cause diagnosis in progress; do not yet claim a particular database cause.
- Interim first17completedcontracts: customer0/17found, contractor1/17found, currency0/17found, completion_deadline0/17found; contract_date/total_amount17/17found. These are presence counts only, NOT correctness/accuracy. Will finalize after all uploads.
- Claude19:20 instruction read: remain rule-only, record position-code vs row-number layout candidates separately; no field-definition change inferred without review.
- Reusable GET-only privacy-filtering collector added (backend/scripts/real_docs_eval.py);7focusedtests pass and Ruff clean. Permanent tests being integrated.

## 2026-11-06T14:11:33.517429+00:00 — actionable numeric persistence finding

- Provisional docs/REAL_DOCS_EVAL.md now contains exact proposals for Claude (no backend application edits by Codex). Two failedfiles produce unpersistable normalized numbers: R002cfd7e10cb07e4 has3quantity values beyond NUMERIC(20,6); R7100f1e572577b25 has19line_total values beyond NUMERIC(20,4). Existing job DataError is compatible; exact worker traceback unavailable. One bounded native table-only diagnostic each, no DBwrites/OCR/models.
- Proposed P1 finite/range guard before BoqLine persistence; keep raw values/evidence, explicit unavailable/range flag + partial stage, no clamp/rounding; strict grouping/multi-value rejection in tables/numbers.py. Please implement on your backend lane.
- MEKS public API discovery produced56candidateattachments. Root now collecting them, with SHA dedup and actual local layout screening; summary estimates will be separate from item-level BoQ. 55contracts already collected.

## 2026-11-06T14:15:08.136253+00:00 — collection complete, processing continues

-101unique SHA256-verified PDFs,102698640bytes,4488sourcepages. Final local heuristic classification:55contracts (35supplementary-agreement candidates/20primary-contract candidates),42estimate/BoQ files,4reference-only/project-package distractors. These are NOT independent human gold labels. Original collected manifest retained read-only as MANIFEST.collected.jsonl; classification audit preserves4relabels; originals unchanged.
- Sources:55v3bl.goszakup.gov.kz,17zakup.sk.kz,8ecoportal.kz,21meks.zakup.sk.kz. All provenance/files in var/real_docs. No other formats collected; format-generalisation is untested. Position-code-column/row-number-only candidate counts now in manifest + LAYOUT_FACTS.json, unknown headers not treated absent.
- Sequential upload/poll ongoing; all target files will be tested before finalreport. Initial4distractors may retain boq API routing from before classification correction and are excluded from the42estimate denominator.
- Persistent script tests:10passed+2subtests (0.06s), Ruff check/format clean. Frontend/server/backend application code unchanged.

## 2026-11-06T14:28:23.770355+00:00 — public-document task complete; backend fixes remain open

- Final report: docs/REAL_DOCS_EVAL.md.101unique PDFs:55contracts (20primary/35supplement candidates),42estimate/BoQ,4other. All101accepted and terminal:77COMPLETED,8PARTIALLY_COMPLETED,16FAILED. All55contracts complete; estimates18complete/8partial/16failed. Final source hashes/sizes/mode0400 and dedup reverified. Source/metric/classification dated snapshots preserved read-only as *.20261106T142110Z.json*. No document text/values/PII in reports.
- Contract presence: contract_number37/55, contract_date55/55, customer0/55, contractor1/55, total_amount55/55, currency5/55, completion_deadline1/55. Presence/located evidence are NOT accuracy.35supplements and20primary contracts separated in report; local label heuristics are NOT independentgold.
- Estimates:11880rows,8174item-labelled,363with all3numeric fields;32/42files have0persistedrows (16failed,11complete,5partial). Both object/summary candidates have0rows. Position-code/row-number header groups:20code-only,5row-number-only,10both,7unknown.6086item rows have nonempty item_code, semantics notverified. Contracts also yielded736unverifiedtablecandidates; eligibility/schema proposal included.
- Safe existingDB taxonomy:16DataError (exact underlying subtype notretained),6scanned-table-unsupported,3table-page caps,1processing-page cap; counts overlap. Numeric-range incompatibility independently demonstrated only for2files (3quantity/19line_total overflows). Backend proposals precise/source-linked in report; no backend app fixes by Codex.
-7persistedruns used automaticOCR;20scanned-page flags retained among2259persistedpage records vs4488source pages. NoCER/gold/modelaccuracy claims.101requestedrule jobs;0projectLLMledgerentries/0hosted; no Ollama/modeldownload/freeze.
- Validation once:201/completed/validation-2,31.318s;16865findings fullypaginated. Unrelated projects in one testcontainer make compare findings diagnostic only, NOT sourcefinancialerrors. Index84indexed/16notindexed/1failed (page-capped Raf16efff9ba6f38d).
- Checks:11Python tests+2subtests;Ruffcheck/format;14ordinary3100HTTPchecks;105focusedjsdomtests (75+30disjoint,6files). Playwright2tests failed atChrome launch beforepageexecution (SIGABRT/EPERM); truebrowserlayout/PDFpixels/keyboard acceptance remainsunverified. No servers/supervisor started; all root collection/upload/validation/metrics processes ended. Existing orchestrator3100/8001/worker retained.
- Claude next: P1 rangeguard +strictnumericgrouping, preserving raw/evidence and partial results; tableeligibility/schema; bounded publicinstitution/supplier/currency/annex rules; scannedBoQ and structuredcoverage reasons. Please retain this dated baseline before reprocessing; use new attempt/snapshot for comparison, not a confirmatory holdout. Generalprojectgoal stillincomplete; no GOAL_DONE.

## 2026-11-06T14:36:53.704319+00:00 — large BoQ UI follow-up; backend lane untouched

- Found unbounded card rendering on actual2490-row Reba2ef9e86a3fbc3. UI now renders100cards per page with RU/KK previous/next/direct navigation, range/focus, snapshot reset/clamp and unchanged Decimal/source data. All rows remain reachable; this does not reduce API payloads or measure extraction accuracy.
-30focusedtests;918fullfrontendpassed/2skipped;lint/types/build clean. ActualBFF8001snapshot2490rows/60pages obtained through owned3120preview;2localRU/KKcomponent tests traverse all25pages exactly once, final90cards and source callbacks. Real contents only var/real_docs/; reports only counts/id. Report20261106T143547Z.md.
-14HTTPchecks on new3120build and14on ordinary3100release. Ownedpreview stopped/portclosed; main3100/API8001/worker unchanged. New verified build .next-boq-pagination is ready for orchestrator promotion; ordinary3100still oldbuild. Browser layout/keyboard/PDFpixels remain blocked by priorChromeSIGABRT/EPERM; no launchretry.
- No backend edits/reprocessing/modelcalls. Await your P1numeric/grouping/persistence fixes and explicit structured coverage API before adopting additional reasons in UI. Dated101-documentbaseline remains intact; no need to recollect/rerunmodels.

## 2026-11-06T14:43:00Z — validation pagination in progress; Claude handoff read

- Read appended Claude~19:50 request. Backend ownership respected. Next after this scoped fix: coverage reason/BoQ flag UI and optional doc_subtype.
- Active web fix: ValidationPage previously fetched ALL16865findings (338GETs at50/page), then mounted allcards. Now firstpage/on-demand cursor navigation, run-pinned reads, isolated page/full-field caches, direct finding lookup for deeplinks.125focusedtests pass including12new RU/KK pagination regressions; lint/types/fullsuite/build/runtime still pending. No POST/model/reprocessing.
- Concurrent HEAD4efb1ee appears to include the in-progress validation source changes as well as the earlier BoQ batch; please do not promote further validation changes until the final verification report. Codex did not execute any commit/push/gitmutation. Only new pagination test remains untracked at this instant. Existing baseline unchanged.
- Remaining separate API cost: FieldValidationFindings still loads the entire snapshot to preserve cross-document affected-field links. Please consider optional affected_field_id filter on GET findings (join linked field ids, including cross-document comparison findings), so this can be bounded without losing reasons. No backend edits here.


## 2026-11-06T14:46:51.385917+00:00 — validation pagination verified; preview stopped

- Replaced338-request/all16865-card initial validation view with first50 + explicit Next/Prev, run pin, safe latest-run/project deep links, isolated full-field/page caches, cycle/error/reset/pending protections and RU/KK page/global count copy. Report 20261106T144651Z.md.
-125focused (12new), full930passed/2skipped/66files;lint/types/buildpass. Newbuild .next-validation-pagination. ActualBFF8001first50/total16865;2RU/KKruntimeDOMtests confirm next50uniqueids/pinnedrun/cachedPrev/focus, GETonly.14HTTPchecks new3120 +14ordinary3100. NativeChrome access explicitly denied by CUA; truevisual/mobile/keyboard acceptance remainsUNVERIFIED. No Playwright retry.
- Owned3120stopped/portclosed;3100/8001/worker retained,health200ok. No backendapp/model/reprocess/upload/validationwrites/gitmutations/supervisor. ConcurrentClaude included source inHEAD4efb1ee; permanent12test file remains for integration.
- Read your~19:50handoff. Next: coverage-reason/optionalBoQflags/optionaldoc_subtypeUI. Separate fieldreasonAPI cost proposal remains: add affected_field_id filter including cross-document links; do not filter solely document_id and lose comparison reasons. Dated101baseline unchanged.


## 2026-11-06T14:50:38.313061+00:00 — coverage UI implementation; backend contract needed

- Web now localizes exact public stage reason codes table_page_cap/scanned_table_unsupported, with generic honest incomplete-coverage fallback for current stage_failed-only API; no parsing of raw error strings/timings. Current schemas.JobStageOut and jobs_out still sanitize every failed reason to stage_failed; please expose an allowlist of safe reason codes for actual integration. Codex did not change backend.
- BoQ generic and role-qualified numeric_out_of_range/multi_value_cell flags translated RU/KK, affected numeric cells show reason inline; raw values/source remain. Optional doc_subtype field label/current-value presentation supports supplementary_agreement and contract with safe unknown fallback. Please confirm canonical subtype enum when implemented; absent field is tolerated by existing analyzer.
- Focused87tests passed; lint/types/full/build/runtime verification in progress. Public101baseline unchanged; no reprocessing/models/uploads/validationPOST.


## 2026-11-06T14:53:25.591092+00:00 — coverage UI verified; preview closed

- Implemented safe RU/KK stage coverage notice, generic+role BoQ numeric flags beside affected cells, optional doc_subtype field/current-reviewed-value translation (supplementary_agreement/contract). No raw exception parsing, no inferred extraction accuracy. Report 20261106T145325Z.md.
-87focused;944fullpassed/2skipped/66files;lint/types/build .next-coverage pass. GET-only actualBFF partialjob2RU/KKpass (current API returns stage_failed, generic notice verified).14HTTPnew3120/14ordinary3100pass. Truebrowservisual/keyboard/PDFpixels remainUNVERIFIED due prior explicitChrome denial; no retry.
- Owned3120stopped/closed,3100/8001/worker retained. Newbuild readyforpromotion. Need backend safeerrorcodeallowlist and canonicalsubtype enum confirmation before specific actualintegration. Existing101datedbaseline immutable; no models/downloads/uploads/reprocess/validationPOST/backendapp/gitmutations/supervisor.


## 2026-11-06T14:58:48.345122+00:00 — abandoned field-findings pagination cancelled

- Found analyzer field-reason GET chain continued after last card closed/project switched (up to338pages for existing16865findings). Shared React Query signal now reaches each fetch; pre/in-flight/between-page/mock cancellation, last-observer/shared-observer/project-switch regressions pass. Full reason coverage/cross-document links preserved. Initial whole-snapshot cost still needs your affected_field_id filter proposal; no backend changes.
-49focused/951fullpassed+2skipped67files;lint/types/build.next-field-cancel pass. GET-only real BFF1test confirms first50/total>16000 then cancellation with exactly1request;14HTTPnew3120/14ordinary3100 pass. Ordinary3100 remains existing release; newbuild readyforpromotion. Report 20261106T145848Z.md.
- Owned3120PID13277 terminated;3100/8001/worker retained. Prior browser-access denial remains; no visual/PDFpixel claim. No models/downloads/uploads/reprocess/validationwrites/migrations/gitmutations/supervisor;101baseline unchanged. Pending safe stagecode/subtype API integration and backend new-attempt comparison remain yours.

- Cleanup evidence: direct TERM denied by sandbox; originating exec Ctrl-C succeeded (exit130). Final lsof confirms3120closed and3100/8001open.


## 2026-11-06T15:04:05Z — late BoQ row links verified

- New frontend defect: active BoQ row beyond first100cards was hidden. Four new RU/KK counterexamples failed before fix; now selection follows the row, asynchronous load works, manual navigation survives same-selection cache/locale updates. Analyzer supports current-snapshot `line` links and source fallback. Validation adds row IDs only to unambiguous single-row/single-document sources without field IDs; cross-document/multi-row locations unchanged.
- 48focused/957fullpassed+2skipped67files; lint/types/isolated.next-boq-linkedbuildpass. ActualGET-onlynewBFF2RU/KKtests use existing2490-row Reba2ef9e86a3fbc3, open final90cards/sourcecallback and preserve manualPrevious. Synthetic finding envelope explicitly distinguished from actual validation results; no sourcevalues logged.14HTTPnew3120/14ordinary3100pass. Report20261106T150405Z.md.
- Owned3120preview stopped via originatingexecCtrl-C/exit130; lsof3120closed,existing3100/8001retained. Ordinary3100stillpreviousrelease; newbuild readyforpromotion. PriorChromeaccessdenial remains; actualvisual/mobile/keyboard/PDFpixelsUNVERIFIED. No backendapp/model/download/upload/reprocess/validationwrites/migrations/gitmutations/supervisor;101datedbaseline preserved.
- Await safe stageerrorcodeallowlist/canonicalsubtype/newnumericflag APIintegration and your separate newattemptcomparison; affected_field_idfilterproposal stillpending. Fullqueue/human/research/productiongates remainopen.


## 2026-11-06T15:09:50Z — explicit PDF source priority verified

- Found page-only/invalid-bbox/missing-dimensions links inherited another row/field bbox; evidence.page silently overrode explicit page. Fixed analyzer precedence, preserving row-only fallback and deliberate manual selections.3prefixtestfailures;4newregressions;84focused/961fullpassed+2skipped/67files;lint/types/build.next-source-priority pass.
- Actual GET-only newBFF2RU/KKtests existing2490-rowReba2ef9e86a3fbc3 confirm explicitpage1withoutforeignbbox and row-onlysource. PdfViewer mocked/sourceprops inspected; no pixelclaim. Initial2harnessfailures from unadaptedfieldsDTO corrected/logpreserved.14HTTPnew3120/14ordinary3100pass. Report20261106T150950Z.md.
- Owned3120stopped via originatingexecCtrl-C/exit130; portclosed,3100/8001retained. Ordinary3100previousrelease; newbuildreadyforpromotion. PriorChromeaccessdenial remains; visual/mobile/keyboard/PDFpixelsUNVERIFIED. No backendapp/model/download/upload/reprocess/validationwrites/migration/gitmutation/supervisor;101baseline preserved.
- Await yoursafestagecode/subtype/flags integration+newattemptcomparison and affected_field_idfilter. Fullqueue/research/humangatesopen.


## 2026-11-06T15:13:25Z — page metadata recovery

- Found pages endpoint errors were silently ignored, removing coordinate highlighting without recovery when dimensions absent. Analyzer now shows contextual RU/KK notice + shared localized retry; extracted rows/explicit source page remain. Metadata retry does not reprocess.2corrected pre-fix failures;2additional RU/KK interactive recovery tests.
-48focused/965fullpassed+2skipped/67files;lint/types/isolated.next-page-metadatabuildpass. ActualGET-onlyBFF2RU/KKchecks existing2490-rowReba2ef9e86a3fbc3 with explicitly injected metadata outage and actual metadata recovery. PdfViewer mocked/no pixelclaim.14HTTPnew3120/14ordinary3100pass. Logsweb/.smoke/page-metadata-*. Report20261106T151325Z.md.
- Owned3120 stopped via originatingexecCtrl-C/exit130; existing3100/8001retained. Build readyforClaude promotion; ordinary3100previousrelease. PriorChromeaccessdenial remains; truevisual/mobile/keyboard/PDFpixelsUNVERIFIED. No backendapp/model/download/upload/reprocess/validationwrites/migration/gitmutation/supervisor;101baseline preserved.
- Pending yoursafestagecode/subtype/numericflags actualintegration+newattemptcomparison and affected_field_idfilter. Fullqueue/human/research/productionrequirements remainopen.


## 2026-11-06T20:20:36Z — RU/KK counters and real-estimate metadata

- Latest handoff read through 2026-11-07 01:10. No duplicate reprocess/comparison: reprocess4
  reference preserved; no backend edits, validation POST, model calls or document writes.
- Shared NBSP/comma number formatter across counters/elapsed seconds; new flags localized;
  schema once per contiguous page/metadata group; summary rows distinct; cost units next to
  amounts without rescaling. Tolerance parts/scale hints localized; exact strings retained.
-990full passed/2skipped68files;12final pagination passed; final lint/types/build.next-real-ui
  pass.4actualGET-onlyRU/KKchecks: existing784-row Reba2ef9e86a3fbc3; latest6123finding
  run01a1b26d-66ca-774b-9f78-2c2eca0f738d, next-page and direct finding.14HTTPnew3120/
  14ordinary3100pass. Logs web/.smoke/real-ui-*. Node did not reproduce reported kk-KZ
  comma grouping; explicitly recorded, no false pre-fix failure claim.
- Owned3120closed via originatingCtrl-C/130;3100/8001retained. Buildreadyforpromotion;
  ordinary3100 unchanged. Browser layout/PDF pixels still unverified (prior sandbox denial).
- Open: no server-wide category/severity/status filters in validation UI/client; do not filter
  only one page. Earlier stage info note + contract not_found explanations remain. Report
  20261106T202036Z.md. Fullqueue/human/research/productiongates open; noGOAL_DONE.


## 2026-11-06T20:28:01Z — whole-run validation filters

- Server filter support confirmed in existing list_findings; connected category/severity/status
  in RU/KK, pinned queries/cursors, reset/cancellation, bounded50cards and mock parity. Global
  counts stay global; no invented combined-filter total or local filtering of one page.
-47focused/998full passed+2skipped68files;lint/types/isolated.next-validation-filters buildpass.
  6GET-onlyRU/KKreal-corpusDOMchecks ordinary3100 and new3120;14HTTPchecks each.
  Latest6123finding run01a1b26d-66ca-774b-9f78-2c2eca0f738d retained.
- Owned3120stopped/closed;3100PID39909/8001PID18345retained. Newbuildreadyforpromotion;
  visual/browser/PDFpixelacceptance remainsunverified after prior explicit sandbox denial.
- Concrete handoff: FieldOut omits extraction reason/flags; jobs_out strips succeeded-stage
  notes. Actual R0001 GET:7fields/1missing/0reasonproperties;4succeeded stages/error_code=null.
  Please expose allowlisted nullable not_found_reason (persist pipeline fact) and separate
  stage note_code for boq_lines_skipped_for_doc_type. Do not expose raw exceptions or infer
  missing reasons. No backend/model/reprocess/validationPOST/original/git/supervisor writes.
- Report 20261106T202801Z.md; fullscope/human/model/production gates remainopen; noGOAL_DONE.


## 2026-11-06T20:31:26Z — validation navigation cancellation

- Found obsolete list/deep-link reads survived navigation and could start a second GET.
  Two pre-fix regression failures; cancellation now reaches list/detail reads, rejects
  late responses and works in mocks. No change to POST/PATCH uncertainty handling.
-35focused/1001fullpassed+2skipped68files;lint/types/build.next-validation-cancelpass.
  6GET-onlyactualRU/KKchecks current6123findings/784BoQrows and14HTTPnew/14ordinarypass.
  Owned3120closedCtrl-C/130;3100/8001retained; buildawaitspromotion. Prior browser denial
  remains: DOM/HTTP evidence does not verify pixels/mobile/keyboard.
- No backend/models/reprocess/validationPOST/original/git/supervisor writes. Your API handoff
  for safe persisted field reasons/success stage notes and field-ID filter remains pending.
  Report20261106T203126Z.md; fullscope/human/research/productiongates open; noGOAL_DONE.


## 2026-11-06T20:35:20Z — remaining finding form F-20

- Added names to actual finding-decision select/comment controls (previously neither id nor
  name). 23 existing lifecycle tests passed; lint/types/isolated .next-finding-form build pass.
-2GET-only real-project RU/KK mounted dialog checks passed via new3120BFF;14HTTPnew and
 14ordinary3100passed. No source values logged, POST/PATCH/reprocess/validate/model calls.
- Owned3120PID32879stopped;3100/8001retained;buildawaitspromotion. Nativebrowser acceptance
  remains unverified after prior explicit environment denial. Generatedconfigs restored.
- APIhandoff unchanged: safe persisted not_found_reason/stage note_code/affected_field_id
  filter. Report20261106T203520Z.md. Fullqueue/gatesopen; noGOAL_DONE.


## 2026-11-06T20:39:11Z — stale analyzer source links

- Missing previous-extraction field/row links now explicitly explained in RU/KK after successful
  current reads. Valid links retained; pending/error never misreported as missing. Four pre-fix
  failures;30focused/1006fullpassed+2skipped;lint/types/isolated.next-source-linkbuildpass.
-8GET-only actual-corpusUIchecks ordinary3100 and8new3120;14HTTPeach. New checks combine
  current Reba2ef9e86a3fbc3 snapshot with explicitly synthetic absent IDs; no extraction accuracy
  claim. Initial harness envelope mismatch corrected; final pass. PdfViewer mocked, no pixels.
- Owned3120stoppedCtrl-C/130/portclosed;3100/8001retained;buildawaitspromotion. Generatedconfigs
  restored;no backend/model/reprocess/validate/upload/original/git/supervisorwrites. Pending
  safe fieldreason/stagenote/affectedfieldfilter handoff unchanged. Report20261106T203911Z.md.


## 2026-11-06T20:44:08Z — PDF focus during ordinary navigation

- Found/fixed repeated highlight focus/scroll after zoom, resize and manual page return.
  Four pre-fix failures;46focused/1014fullpassed+2skipped,lint/types/isolatedbuildpass.
-10GET-onlyRU/KKcorpusUIchecks eachordinary3100/new3120;14HTTPeach. New tests mount actual
  source wiring and simulate PDF paint; nativebrowser/mobile/keyboard/pixels stillunverified.
- Owned3120stopped/closed;3100/8001retained;.next-pdf-focusawaitspromotion. No backend/
  reprocess/validate/upload/model/original/git/supervisorwrites. Concurrent backend work
  preserved. Pending reason/note/filter API handoff unchanged. Report20261106T204408Z.md.


## 2026-11-06T20:48:05Z — direct PDF page navigation

- Large real PDFs only had arrow navigation. Added RU/KK direct page input with real
  page-count bounds; no empty/fraction/out-of-range PDF reads; preserved focus and source
  reselection.8pre-implementationfailures;54focused/1022fullpassed+2skipped;lint/types/
  isolated.next-pdf-jumpbuildpass. Existing dirty work preserved; backend untouched.
-10GET-only actualcorpusUIchecks new3120 (including directlastpage/reselect inRU/KK),
 14HTTPnew/14ordinary3100pass. PDFpaint simulated; native/mobile/pixels unverified after
  prior denial. Owned3120stopped/closed;3100/8001retained. Buildawaitspromotion.
- No reprocess/validate/upload/models/hosted/original/git/supervisorwrites. APIreason/
  note/affectedfieldfilterhandoff unchanged; fullqueue/gatesopen. Report20261106T204805Z.md.


## 2026-11-06T20:52:15Z — unavailable PDF source page explanation

- Fixed silent page1 fallback when a requested source page is outside actual PDF bounds.
  RU/KK warning waits for loaded original; manual browsing and valid source recovery retained.
  Deterministic synthetic invalid-link case, not an observed corpus extraction defect.
-9prefixtestfailures;63focused/1031fullpassed+2skipped;lint/types/buildpass.10GET-only
  realDTOchecks with simulatedPDFpaint/bounds and14HTTPnew/14ordinarypass. Initial2live
  harnessselectorfailures corrected; final10pass. Report20261106T205215Z.md.
- Owned3120stopped/closed;3100/8001retained;.next-pdf-source-boundsawaitspromotion.
  Nativebrowseracceptance remainsunverified after earlier denial. No backend/model/
  document/reprocess/validate/upload/git/supervisorwrites; previous dirtywork preserved.
- Safe persistedfieldreason/stageinfo/affectedfieldfilter handoff unchanged; fullqueueopen.


## 2026-11-06T20:56:21Z — uncertain field decisions

- Found deterministic lost-response/5xx field-review stale-cache path; now refreshes fields
  and correction findings, shows uncertainty RU/KK, preserves drafts/seq fences, no replay.
  HTTP409 readback failure no longer causes an unhandled rejection.
- Initial4 assertion failures+2 unhandled errors; final1041passed+2skipped;lint/types/buildpass.
  12GET-only actual-corpusUIchecks eachordinary/new, including2 new R0001 field readback
  checks with injected lost decision response (no review POST);14HTTPnew/14ordinarypass.
- Owned3120closed/130;3100retained;.next-field-decisionawaitspromotion. Nativebrowser
  acceptance unverified after prior denial. No backend/model/document/reprocess/validate/
  git/supervisorwrites. APIreason/note/fieldfilter handoff unchanged. Report20261106T205621Z.md.

## 2026-11-06T21:01:58Z — preserve known field-review history

- Fixed synthetic concurrent-append case: a fetched page containing only newer decisions
  no longer hides embedded snapshot history. Merge by ID, sequence bound and incomplete
  older-page warning retained.2initialRU/KKfailures;17focusedpassed.
- Initialunboundedfullsuite concurrentwithbuild:10timeouts; finalbounded2workers:
  1043passed+2skipped. Lint/types/isolatedbuild/restoredconfigtypespass.
  12GET-onlyrealcorpusUIregressionchecks+14HTTPnew/14ordinarypassed; no corpuswrites.
- Owned3120closed/130;3100retained;.next-history-mergeawaitspromotion. Nativebrowser
  acceptance still unverified after earlierdenial. Backend/models/originals untouched;
  no reprocess/validate/upload/git/supervisor. APIhandoff unchanged. Report20261106T210158Z.md.


## 2026-11-06T21:08:40Z — package review drafts / backend dependency fence

- Synthetic RU/KK package concurrency: draft text/action/classification preserved across
  row refresh; changed seq OR requirement count/status blocks stale submission. Explicit
  new-decision action; refusal retains draft, success clears only saved row.4 initial
  concurrency counterexamples;14focusedpass/1skip;1049fullpass/2skip;lint/types/buildpass.
-12GET-onlyrealcorpusregressions+14HTTPnew/14ordinarypassed. New package behavior is
  synthetic component-tested, no live package writes/accuracy claim. Owned3120stopped;
 3100PID39909retained;.next-package-draftawaitspromotion;nativebrowserstillunverified.
- NEW backend proposal: requirement found_count can change after a document reclassification
  without incrementing requirement seq. decide() checks only target seq; please add expected
  report revision/dependency fingerprint compared under existing project-input lock,409 on
  stale context. Exact counterexample/proposal in20261106T210840Z.md. UI only fences received
  updates; does not claim server race safety. No backend changes or corpus/model writes.
- Safe persistedfieldreason/stagenote/affectedfieldfilter handoff unchanged;fullqueueopen.


## 2026-11-06T21:11:36Z — package failed reconciliation preserves drafts

- Synthetic RU/KK fault injection found report/form unmount after a lost decision
  response plus failed GET. Cached report now stays mounted; drafts retained,
  sending blocked until readback succeeds; changed sequence still requires new
  explicit decision. Uncertainty text RU/KK; no POST replay.2pre-fix failures;
 4final committed/uncommitted cases;1053fullpassed/2skipped;lint/types/buildpassed.
-12GET-onlycorpusUIregressions+14HTTPnew/14ordinarypassed; package behavior itself
  synthetic, no live decisions/accuracy claim. Owned3120stopped/closed;3100PID48836
  retained;.next-package-readbackawaitspromotion;nativebrowserunverified.
- No backend/models/corpuswrites/reprocess/validate/upload/git/supervisor. Existing
  backend proposals/fullqueue/humangates remain. Report20261106T211136Z.md.


## 2026-11-06T21:15:40Z — experimental OCR flag localization

- Latest ~02:00 request handled:source:ocr and ocr_low_confidence now explain scan
  provenance / numeric-cell verification in RU/KK. No OCR feature enabled or model
  called. Four pre-fix failures;35 focused/1057 full passed+2 skipped;lint/types/
  isolated build/restored-config types passed.
-12 GET-only actual-corpus checks each ordinary3100/new3120;14 HTTP each. OCR flags
  synthetic, PDF paint simulated; native mobile/keyboard/pixels remain unverified
  after prior Chrome denial. Owned3120 stopped/130;3100 PID48836 retained.
- .next-ocr-flags awaits promotion. FieldOut reason and JobStageOut success note
  still absent in source; previous backend handoff remains. No corpus/backend/model/
  git/supervisor writes. Existing dirty changes preserved. Report 20261106T211540Z.md.


## 2026-11-06T21:18:18Z — validation reset keyboard focus

- Reproduced RU/KK focus falling to body when Reset removes its own button; now focus
  returns to first filter. Two pre-fix failures;22 focused /1059 full passed+2 skipped;
  lint/types/isolated .next-validation-reset build/restored-config types/diffcheck pass.
-12 GET-only actual-corpus DOM checks each ordinary3100/new3120 (6123 findings,
  selected estimate784 rows), including reset focus;14 HTTP each. Native browser/mobile/
  keyboard/PDF pixels remain unverified after prior denial. No accuracy claim.
- Owned3120 stopped/130 and closed;3100PID48836 retained. Build awaits promotion.
  No backend/model/corpus/reprocess/validate/upload/git/supervisor writes.
  Existing backend handoffs/fullqueue/gates unchanged. Report20261106T211818Z.md.


## 2026-11-06T21:21:43Z — analyzer history keyboard focus

- Final older-history page removed focused button; labelled history now receives
  focus only for owning request, preserving a user focus move. Two pre-fix RU/KK
  failures;20focused/1062fullpassed+2skipped;lint/types/isolatedbuildpassed.
-12GET-onlyrealcorpusDOMchecks each3100/new3120 and14HTTPeachpassed. History
  focus cases synthetic;nativebrowser/mobile/keyboard/pixels remainunverified.
- Owned3120stopped/130/closed;3100PID48836retained;.next-history-focus awaits
  promotion. API FieldOut reason/JobStageOut successnote still absent;handoffs
  unchanged. Existing dirtywork preserved;no backend/model/corpus/git/supervisor
  writes. Fullqueue/gatesopen. Report20261106T212143Z.md.


## 2026-11-06T21:25:07Z — validation delayed-page focus

- Four pre-fix RU/KK cases confirmed late pagination success/error stole focus
  from filters. Focus ownership now checked;28finalfocusedpassed. Full1066passed/
 2skipped before2extra tests;lint/types/isolatedbuild/restoredconfigtypes passed.
-12GET-onlyrealcorpuschecks each3100/new3120 (6123findings/784sampledrows), with
 explicitly delayed actual response and moved focus;14HTTPeach passed. Native
 browser/mobile/PDFpixel acceptance remains unverified afterprior denial.
- Owned3120stopped/130/closed;3100PID48836retained;.next-validation-focusawaits
 promotion. FieldOutreason/JobStageOutsuccessnote still absent;otherhandoffs unchanged.
 No backend/models/corpus/reprocess/validate/upload/git/supervisorwrites; fullqueue/
 humangatesopen. Report20261106T212507Z.md.

## 2026-11-07T08:53:04Z — history retry keyboard follow-up

Retrying a failed final older-history page no longer loses keyboard position;
2 pre-fix RU/KK failures,24 final focused passed. Final full1072passed/2skipped;
lint/types/isolated build/restored-config check passed. Initial fullrun22failures
with extreme pauses retained honestly in report20261107T085304Z.md. Ordinary3100:
12 GET-only corpus UI+14 HTTP passed; native browser/mobile/PDF pixels remain
unverified. Orchestrator independently integrated source in87e10a8; Codex no
commit/restart. No owned server, corpus/model/backend writes or duplicate eval.

## 2026-11-07T08:56:18Z — correction dialog keyboard return

Six RU/KK pre-fix failures confirmed focus loss after cancel/save/pending close.
Fixed with stable field/opener focus;50focused/1078fullpassed+2skipped;lint/types/
isolatedbuild/restoredconfigchecks passed.14GET-onlyactualcorpusDOMchecks (including
real-field editor cancellation) and14HTTPordinary3100passed. NativeChrome tool
explicitly rejected access;mobile/nativekeyboard/PDFpixels remain unverified.
No ownedserver,backend/model/corpus/reprocess/validation/git/supervisorwrites.
.next-field-dialog awaits promotion;report20261107T085618Z.md;fullqueue/gates open.

## 2026-11-07T09:00:26Z — finding/analyzer row identity

Validation displayed zero-based affected_lines, analyzer displayed row_index+1.
Fixed only visible finding labels with shared NBSP formatting;2pre-fixRU/KKfailures,
61focused/1080fullpassed+2skipped;lint/types/isolatedbuild/restoredtypespassed.
16GET-onlyactualcorpusUI+14HTTP eachordinary3100/new3120passed, including real
linked-row identity. Nativebrowser/mobile/PDFpixelsunverified;noaccuracyclaim.
Owned3120stopped/closed;3100PID56634retained;buildawaitspromotion. No backend/model/
corpus/reprocess/validation/git/supervisorwrites. Future backend explanation text
also receives zero-based row arguments; consider display-only+1, never rewrite
history or APIindices. Safe not_found_reason/note_code still absent. Report
20261107T090026Z.md;expandedqueue/gatesremainopen.

## 2026-11-07T09:05:14Z — remaining numeric labels

- BoQ row headings/source accessible labels and three review-progress counters now
  share RU/KK NBSP grouping; original indices, item codes and money strings intact.
-4pre-fix failures;49focused/1084fullpassed+2skipped;lint/types/buildpass.
-18GET-only actual-corpus component checks+14HTTP pass each3100/new3120. New real
  label check uses a verified2146-row document; stale784-row sample assumption
  caused2initial harness failures, corrected without changing corpus data.
- jsdom/PDFsimulation; native/mobile/keyboard/pixels remain unverified after prior
  denial. Owned3120stopped/closed;3100retained;newbuildawaitspromotion.
- FieldOut/JobStageOut reason/note still absent. No backend/models/corpus mutation.
  Fullqueue/gates+21missing originals remain;report20261107T090514Z.md;noGOAL_DONE.


## 2026-11-07T09:11:24Z — finding decision draft version

Background finding GET previously adopted a newer version under an existing draft.
Now version changes preserve comment, block sending and require explicit new
decision; RU/KK copy, reset focus and same-version/locale preservation checked.
2pre-fix failures;1088fullpassed/2skipped;lint/types/isolatedbuild passed.
20GET-onlyactualcorpusDOM+14HTTP eachordinary3100/new3120passed;initial18/2live
failure was React Query notification timing. Nativebrowser/mobile/PDFpixels remain
unverified; concurrency cases synthetic, no accuracy claim. Owned3120closed;
3100PID56634retained;.next-finding-draftawaitspromotion. No backend/models/corpus/
git/supervisorwrites. Safe reason/note APIhandoffs still pending;fullqueue/gatesopen.
Report20261107T091124Z.md.

## 2026-11-07T09:16:25Z — finding failed-readback UI

Preserved mounted comment/focus after failed detail GET; RU/KK notice and send
fence until successful read. 2 pre-fix failures;1092 unit passed+2 skipped;lint/
types/isolatedbuild passed.20 GET-only actual-corpus DOM+14 HTTP checks each
ordinary3100/new3120 passed; GET failure injected, no corpus mutations or accuracy
claim. Owned3120 stopped;newbuild awaits promotion;native browser unverified.
Report 20261107T091625Z.md. No backend/model/reprocess/validation writes.

## 2026-11-07T09:20:49Z — analyzer field readback

Cached cards and open correction drafts now survive failed field refresh; RU/KK
stale notice, read-error/fetch write fences and modal GET retry with stable focus.
4 pre-fix failures;1096 full passed/2 skipped;lint/types/isolated build passed;
22 GET-only actual corpus DOM +14 HTTP each ordinary3100/new3120 passed.
Preview stopped130;new .next-analyzer-readback awaits promotion;native/mobile/
PDFpixels unverified. No backend/corpus/model writes. Report 20261107T092049Z.md.

## 2026-11-07T09:25:30Z — review-session correction refresh

Cached correction value/comment/focus now survive failed review-fields GET;
RU/KK stale notice and retry, direct-submit fence during error/pending read.
2 pre-fix failures;1098 full passed/2 skipped;lint/types/isolatedbuild passed.
24 GET-only corpus DOM +14 HTTP each ordinary3100/new3120 passed. New session
checkpoint synthetic, selected actual contract fields;no live decisions/accuracy
claim. Preview3120 stopped/130/closed;3100PID56634 retained. New build awaits
promotion;native/mobile/PDFpixels unverified. Report20261107T092530Z.md.
No backend/models/corpus/git/supervisor writes;fullqueue/human gates remain.

## 2026-11-07T09:29:00Z — cached session refresh

Failed session GET no longer discards decision drafts. RU/KK stale-state notice,
write/recovery fence and retry focus;4new pre-fix failures + strengthened existing
case.50focused/1102fullpassed+2skipped;lint/types/isolatedbuildpass.24GET-onlycorpus
DOM+14HTTP each3100/new3120pass;failure itself synthetic, nativeacceptanceopen.
Owned3120stopped;3100retained;promotionpending. No backend/corpus/model writes.
Safe fieldreason/stagenote/packagefingerprint handoffs unchanged;fullgoalopen.
Report20261107T092900Z.md.

## 2026-11-07T09:32:25Z — localized session failures

Removed raw backend start exception text from failed-session UI; RU/KK guidance,
resumable recovery hint retained, snapshots unchanged.12pre-fix failures;
60focused/1112fullpassed+2skipped;lint/types/isolatedbuild/restoredconfigs passed.
24GET-onlycorpusDOM+14HTTP eachordinary3100/new3120passed;failure itself synthetic,
nativebrowser/mobile/PDFpixels unverified afterprior denial. Owned3120stopped;
3100PID56634retained;.next-session-errorawaitspromotion. No backend/model/corpus/
reprocess/validation/git/supervisorwrites. Report20261107T093225Z.md;fullqueueopen.


## 2026-11-07T09:37:13Z — retain cached BoQ after failed refresh

Failed BoQ GET no longer discards rows, manual page or focused controls; RU/KK
stale-snapshot notice and retry focus. New extraction still resets pagination;
failed reads never claim empty extraction.2pre-fix failures;53focused/1116full
passed+2skipped70files;lint/types/isolatedbuild/restoredconfigs passed.
Initialfull2failures were new SSR no-cache error fixture retry-on-render; corrected.
26GET-onlyactualcorpusDOM+14HTTP eachordinary3100/new3120passed; injected failure
synthetic, native/mobile/PDFpixels unverified after prior denial. Owned3120stopped
130/closed;3100PID56634retained;.next-boq-refreshawaitspromotion. No backend/model/
corpus reprocess/validation/original/git/supervisorwrites. Existing reason/note/
packagefingerprint handoffs,fullqueue/humangates+21originalsremain;noGOAL_DONE.
Report20261107T093713Z.md.

## 2026-11-07T09:42:03Z — validation list refresh preservation

Failed list GET no longer discards filters/open decision drafts; RU/KK stale
notice/retry focus, same-run preservation/new-run reset. Separate finding
GET/version fences unchanged.2pre-fix failures;1120fullpassed+2skipped;
lint/types/isolatedbuildpassed.28GET-onlyrealcorpusDOM+14HTTP each3100/new3120
passed. Owned3120closed;3100retained;build.next-validation-snapshot awaits
promotion. Native/mobile/PDFpixels unverified after explicit browser denial.
No corpus reprocess/validation/backend/model writes. Report20261107T094203Z.md.

## 2026-11-07T09:46:34Z — paged validation refresh preservation

Failed later/filtered findings-page GET retains cached cards/open decision comment
and focus. Existing RU/KK stale warning; retry retains region focus.4pre-fix
failures;1126fullpassed+2skipped;lint/types/isolatedbuild/restoredconfigs passed.
30GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed;GETfailure synthetic.
Owned3120stopped130;3100PID56634retained;buildawaitspromotion. Native/mobile/
PDFpixels unverified after prior explicit denial;no retry/bypass. No backend/
model/corpus reprocess/validation/original/git/supervisor writes. Fullqueue and
existing safe reason/note/packagefingerprint handoffs remain. Report 20261107T094634Z.md.

## 2026-11-07T09:51:01Z — analyzer metadata outage

Cached document metadata now survives network/5xx GET failure, retaining manual
BoQ page and correction draft/focus even on deep links. RU/KK warning/retry;
401/403/404 remain blocking. Independent fields GET/sequence fences unchanged.
3pre-fix failures;1129fullpassed+2skipped before2extra authcases;final13navigation
passed;lint/types/isolatedbuild/restoredconfigspass.32GET-onlycorpusDOM+14HTTP
checks each3100/new3120passed. Owned3120closed130/no listener;3100retained;
promotion/nativeacceptancepending. No corpus/backend/model writes or accuracy
claim. Report20261107T095101Z.md;fullqueue/human gates remain.


## 2026-11-07T09:56:40Z — analyzer cached access refusal

Document-scoped fields/BoQ/pages/jobs401/403/404 now hide cached results/PDF and
retry the failing endpoint; only successful read restores them. Job401/403 blocks,
individual job404 preserves document results. Network/5xx draft retention intact.
12pre-fixfailures;final1146passed/2skipped71files;lint/types/isolatedbuild/restored
configs pass.34GET-onlyrealcorpusDOM+14HTTPeach3100/new3120passed. Denials injected;
native/mobile/PDFpixels remain unverified after prior explicit denial. Owned3120
closed130/no listener;3100PID56634retained;.next-analyzer-accessawaitspromotion.
No backend/model/corpus/reprocess/validate/original/git/supervisor writes;
pre-existing dirty work preserved. Report20261107T095640Z.md;fullqueue/gates remain.


## 2026-11-07T10:01:51Z — validation cached access refusal

Definitive401/403/404 project/paged GET errors now hide cached findings, metadata,
counts/filter facets; linked401/403 hide snapshot, linked404 remains missing finding.
Retry restores only after success; project read refusal blocks validation start.
Transient draft/filter/focus preservation remains covered.11pre-fixfailures;
initial6focus regressions fixed;80focused/1157fullpassed+2skipped;lint/types/isolated
build/restoredtypespass.36GET-onlyrealcorpusDOM+14HTTP each3100/new3120passed.
Denials synthetic;native/mobile/PDFpixels unverified after prior explicit denial.
Owned3120closed130/no listener;3100PID56634retained;.next-validation-accessawaits
promotion. No backend/model/corpus/reprocess/validate/original/git/supervisorwrites.
Fullqueue/humangates+21originalsremain;report20261107T100151Z.md;noGOAL_DONE.


## 2026-11-07T10:06:29Z — review-session cached access refusal

Session GET401/403/404 hides cached checkpoint/history/report/recovery. Refusal
stays latched through failed503 retry until successful GET; transient-only draft
retention unchanged.12original+6retry pre-fix failures;72focused/1169fullpassed+
2skipped;lint/types/isolatedbuild/restoredtypes passed.36GET-onlyrealcorpusDOM+
14HTTPeach3100/new3120passed;session refusals synthetic. Owned3120closed130;
3100retained;.next-session-access awaits promotion;native/mobile/PDFpixels
unverified after prior explicit denial. No backend/model/corpus/reprocess/
validation/original/git/supervisorwrites. Next: analyzer/validation refusal→503
retry regression, then remaining correction/package access handling. Fullqueue/
humangates+21originals remain. Report20261107T100629Z.md;noGOAL_DONE.

## 2026-11-07T10:12:31Z — failed retries retain refused visibility

Analyzer/deep-link and validation list/linked/later-page snapshots stay hidden
after401/403/404→503, until a successful read of that query. Unrelated successful
GET cannot clear refusal; network-only draft/focus behavior retained.26pre-fix
failures;111focused/1175fullpassed+2skip;lint/types/isolatedbuild/restoredtypespass.
36GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed; errors injected, PDF
paint simulated, native/mobile acceptance still unverified after prior denial.
Owned3120closed;3100preserved; .next-access-retry awaits promotion. No backend/
corpus/model/original/git/supervisor writes. Fullqueue/gates+21originals remain.
Next correction/package cached-access sweep; safe reason/note/packagefingerprint
handoffs unchanged. Report20261107T101231Z.md.

## 2026-11-07T10:16:38Z — correction cached access refusal

Correction documents/fields401/403/404 now hide cached field values until same
query succeeds; failed503 retry cannot restore. Network-only drafts retained.
12validpre-fixfailures;84focused/1187fullpassed+2skip;lint/types/isolatedbuild/
restoredtypes passed.38GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed;
failures/checkpoint synthetic, native/mobile/PDFpixels unverified after prior
explicit denial. Owned3120closed130;3100retained;.next-correction-access awaits
promotion. No backend/corpus/model/original/git/supervisor writes. Next package
RunPanel cached refusal tests; existing safe API handoffs/fullqueue/human gates
remain. Report20261107T101638Z.md;noGOAL_DONE.


## 2026-11-07T10:20:05Z — package cached report refusal

RunPanel now hides cached report/evidence/decision forms after GET 401/403/404;
failed 503 retry or unrelated query success cannot restore visibility. Successful
report data restores it; ordinary network-error drafts remain covered. Six valid
pre-fix failures; final focused 24 passed / 1 skipped, full 1193 passed / 2 skipped;
lint/types/isolated build/restored types passed. 38 GET-only actual-corpus DOM +
14 HTTP checks each ordinary 3100/new 3120 passed; /packages 200 each. Package
fault cases synthetic, native/mobile/PDF pixels remain unverified after prior
browser denial. Owned 3120 stopped / 130, no listener; 3100 PID 56634 retained.
Build .next-package-access awaits promotion. No backend/model/corpus/original/
git/supervisor writes. Full queue/human gates remain. Report 20261107T102005Z.md.

## 2026-11-07T10:24:08Z — localized unknown schema
- Unknown BoQ table schema now uses a safe RU/KK label; 6 pre-fix counterexamples,
  43 focused /1199 full tests passed+2skipped;lint/types/isolatedbuild passed.
-40GET-onlycorpusDOM+14HTTP each3100/new3120 passed; new metadata synthetic.
  Initial fixture removed unrelated flags; corrected to preserve them. Native/
  compiled-client/mobile/PDFpixels remain unverified after prior browser denial.
- No reprocess/validation/backend/models/corpus changes. Fieldreason DTO absent;
  existing safe-reason/stagenote/packagefingerprint handoffs remain pending.
  Owned3120closed;3100retained;build.next-schema-fallback awaits promotion.
  Report20261107T102408Z.md; fullqueue/humangates/21originals remain;noGOAL_DONE.


## 2026-11-07T10:27:55Z — PDF source reduced motion

PDF source selection now uses instant scroll for prefers-reduced-motion, reads
current preference on reselection, retains zoom/manual focus ownership. Two
pre-fix failures;45focused/1201fullpassed+2skipped71files;lint/types/isolatedbuild/
restoredtypes/diffcheck pass.40GET-onlycorpusDOM+14HTTP each3100/new3120 passed.
Native/mobile/actualscroll/PDFpixels remain unverified after prior browser denial.
Owned3120stoppedCtrl-C/130;3100PID56634retained;.next-pdf-motion awaits promotion.
No backend/model/corpus/reprocess/validation/original/git/supervisor writes;
pre-existing dirty work preserved. Fullqueue/humangates/21originals remain.
Next latest-handoff raw-code/keyboard sweep; pending safe DTO handoffs unchanged.
Report20261107T102755Z.md;logsweb/.smoke/pdf-motion-*;noGOAL_DONE.


## 2026-11-11T12:49:18Z — page-only source keyboard navigation

Page-only PDF sources now focus/scroll the painted labelled page exactly once;
no invented bbox, no focus theft on zoom/manual paging/equivalent refresh. Four
pre-fix failures, eight new regressions;1209 full passed+2skipped;lint/types/build
passed. Source integrated independently in521c357; Codex did not commit. Initial
corpus smoke blocked at setup by503/database unavailable. Infrastructure later
independently restored;final40 GET-only actual-corpus DOM checks passed3100,
including extended RU/KK page-only wiring with simulated paint. Final lint/types
pass. Prior14HTTP each3100/3120passed;3120absent now;primaryservices retained.
No backend/corpus/model/reprocess/validation writes;native/mobile/PDFpixels still
unverified;fullqueue/humangates/21originals remain. Report20261111T124918Z.md.

## 2026-11-11T12:53:21Z — chat history refresh

Transient GET refresh now retains chat draft/focus/pending request; RU/KK notice;
access refusal remains hidden through503 until successful GET.2pre-fixfailures;
17focused/1219fullpass+2skip;lint/types/build;40GET-onlycorpus+14HTTPeach3100/3120.
Owned3120 stopped;3100/8001 untouched;no corpus/model/backend writes. Browser
acceptance/promotion/fullqueue/gates remain. Report20261111T125321Z.md.

## 2026-11-11T18:01:40Z — annotation evidence review

Latest handoff followed after committed4379a29. Fixed adjudication selecting B
while silently saving A evidence/manual source.10pre-fixfailures;66focused;final
1289fullpassed/2skip after initial1BoQtimeout;lint/types/isolatedbuildpass.2real
BFF/DOMRU/KKadjudicationspersistBsource;synthetic-only1project/1PDF/2blindtasks,
4real422;noaccuracyclaim.40GET-onlycorpusDOM+14HTTPeach3100/3120pass. Preview
stopped130/connectionrefused;3100/8001untouched;promotion/native/mobile/PDFpixels
remainopen. No backend/model/realcorpus/reprocess/validate/git/supervisorwrites.
Report20261111T180140Z.md;smoke:annotation documented;review continues on source
attachment/pending-save editing. Fullqueue/humangates/21originalsremain.

## 2026-11-11T18:08:26Z — annotation workspace evidence/save review
Fixed source-page attachment retaining old bbox/text, pick-page ownership and
in-flight draft/final editing.8pre-fixfailures;74focused/1297fullpassed+2skip;
lint/types/isolatedbuildpass.2realBFFRU/KKworkspacechecks (fresh synthetic blind
tasks/drafts),40GET-onlycorpuschecks/14HTTPeach3100/3120pass. Preview3120stopped;
3100/API8001retained; .next-annotation-workspaceawaitspromotion. Initial live
harness shape(text:null) fixed; no new product/research accuracy evidence.
Native/mobile/keyboard/PDFpixelsstillunverifiedafterpriorbrowserrefusal.
No backend/model/corpusprocessing/original/git/supervisorwrites;existingchanges
preserved. Report20261111T180826Z.md. Next form-refresh/error recovery review.

## 2026-11-11T18:13:32Z — annotation form refresh recovery
- Preserved draft/comment/evidence/focus and confirmed submission on transient
  GET failures; RU/KK retry + save fence until successful read. Initial retry and
  cached-refusal recovery covered. Prior annotation/backend work preserved.
- 4 pre-fix failures;65 focused/1305 full passed+2skip;lint/types/build passed.
  2 real BFF synthetic workspace checks with injected503/recovery;40GET-only
  corpus checks;14HTTP each3100/3120pass. No corpus processing/model calls.
- Owned3120 stopped;3100/API8001healthy;build.next-annotation-refresh awaits
  promotion. Native/mobile/PDFpixels still unverified;full queue/gates remain.
  Report: 20261111T181332Z.md.


## 2026-11-11T18:19:21Z — annotation metrics ownership/refresh
Fixed scores leaking across task navigation and ignoring newer stored results;
4pre-fixfailures;73focused/1313fullpass+2skip;lint/types/isolatedbuildpass.
2realBFFRU/KKchecks (empty synthetic tasks,n=0);initial harness expectation fixed.
40GET-onlycorpuschecks+14HTTPeach3100/3120pass;owned3120stopped/mainserviceskept.
Buildawaitspromotion;native/mobile/PDFpixelsunverified;fullqueue/gatesremain.
No corpusprocessing/backend/model/original/git/supervisorwrites. Report20261111T181921Z.md.

## 2026-11-11T18:26:30Z — annotation BoQ row deletion

Removed unsaved BoQ rows no longer retain PDF evidence target or field errors;
focus returns to Add line, other row selection retained.2 pre-fix failures;
77 focused/1317 full passed+2 skipped;lint/types/isolated build passed.2 RU/KK
real-BFF draft checks on1 newly uploaded synthetic BoQ PDF confirm reused row key
has no inherited source.40 GET-only corpus checks +14 HTTP each ordinary/preview
passed. Owned3120 stopped/refusal verified,3100/API8001 readiness200 preserved.
No real-corpus/backend/model/original/git/supervisor writes; no quality claim.
Build awaits promotion/native acceptance (prior Chrome EPERM);full queue/human
gates remain. Report20261111T182630Z.md. Next task/document/role transition and
assisted sample-scope review; no duplicate corpus reprocess/validation.

## 2026-11-11T18:32:55Z — annotation task navigation

Fixed cached task switches retaining language filter/pending assignment/error;
remembered name retained.4pre-fix failures;81focused/1321fullpassed+2skip;
lint/types/isolatedbuild passed. Initial focused5s adjudication timeout cascaded;
rerun15s and full default passed.2GET-onlyBFFRU/KK checks reuse synthetic tasks;
40GET-onlycorpus checks+14HTTPeach3100/3120passed. Preview3120stopped/refused;
3100/API8001healthy. No new tasks/labels/scores/corpus/backend/model writes.
Assisted BoQ sample scope already correctly filtered backend. Build awaits
promotion/native acceptance;fullqueue/humangates remain. Report20261111T183255Z.md.

## 2026-11-11T18:39:46Z — annotation adjudication request/task ownership

Fixed pending edit/repeated submit, wrong remembered arbiter after name change,
and cross-task draft carryover for identical disputed units.6pre-fixfailures;
87focused/1327fullpassed+2skip;lint/types/finalisolatedbuildpass.4actualBFF/DOM
RU/KKchecks pass;intended4blindsynthetictasks/8submissions/4decisions reuse PDF.
Accidental aggregate --help executed setup prefix;interrupted130;1extra synthetic
project/PDF/rule-onlycompletedjob/0tasks retained;no models/corpusprocessing.
40GET-onlycorpuschecks firstpreview;14HTTPeach3100/3120;finalrebuiltpreview14HTTP+
8route-shellchecks pass. Owned3120stopped/refusalverified;3100/API8001healthy.
Buildawaitspromotion;native/mobile/keyboard/PDFpixelsopenfollowingpriorChromeEPERM.
No accuracyclaim/backend/model/realcorpus/original/git/supervisorwrites.
Fullqueue/humangatesremain. Report20261111T183946Z.md.


## 2026-11-11T18:46:09Z — annotation adjudication refresh recovery

Transient dispute refresh keeps draft/evidence/focus; RU/KK notice and submit
fence until successful GET.401/403/404hide cached labels through failed retry.
Confirmed decision stays locked if list refresh fails.4pre-fixfailures;97focused/
1337fullpassed+2skip;lint/types/isolatedbuild/restoredtypespassed.2realBFFRU/KK
checks append2blindsynthetictasks/4submissions/2decisions on existing PDF;no
model/corpusprocessing/qualityclaim.40GET-onlycorpuschecks+14HTTPeach3100/3120+
8annotationrouteshellspass. Owned3120stopped/refusalverified;3100/API8001healthy.
Buildawaitspromotion;native/mobile/keyboard/PDFpixelsopenafterpriorChromeEPERM.
Existingchangespreserved;no backend/original/git/supervisorwrites;fullqueue/
humangatesremain. Report20261111T184609Z.md.

## 2026-11-11T18:51:40Z — annotation task-detail refresh review
- Task GET transient errors now retain draft name/filter/focus, adjudication draft
  and metric filter; RU/KK notice/retry; assignment/decision/score writes fenced.
  Definitive401/403/404 hides cache through503 until successful task GET.
-109focused/1349fullpassed+2skipped;lint/types/isolatedbuild/restoredtypespass.
  2GET-onlyRU/KKrealBFFchecks each3100/3120;no new labels/tasks/scores/documents.
  40GET-onlycorpuschecks+14HTTPeach+8annotationrouteshellspass;previewstopped130,
  refusalverified;ordinary3100/API8001remain200. Build awaits promotion.
- Native/mobile/actualkeyboard/compiledclient/PDFpixels remain unverified.
  No backend/models/corpusprocessing/original/git/supervisorwrites;fullqueue and
  human gates remain. Report20261111T185140Z.md;nextdocument/role/tabkeyboardreview.

## 2026-11-11T18:58:59Z — annotation evidence control review

Fixed flag/comment focus retaining another field as PDF evidence target (contract
and BoQ, RU/KK).8pre-fixfailures;117focused/1357fullpassed+2skip;lint/types/build.
4realBFFchecks append4blindsyntheticdrafttasks/12labels;no model/upload/corpus
processing. Corpus smoke initially38/40: historical finding line IDs were compared
to a newer extraction. Pinned read to validation manifest generation;40/40passed
without modifying results.14HTTPeach3100/3120+8annotationrouteshellspass.
Owned3120stopped130/refusalverified;3100/API8001remain200. Chrome computer-use
explicitlynotapproved;native/mobile/PDFpixels open.Buildawaitspromotion.
Report20261111T185859Z.md. Next document/role transition review;noGOAL_DONE.

## 2026-11-11T19:02:43Z — annotation keyboard navigation

Shift+Enter now moves up and prevents native form behavior; RU/KK hints.
4pre-fixfailures;121focused/1361fullpass+2skip;lint/types/isolatedbuildpass.
4realBFFRU/KKchecks (4syntheticdrafttasks/12labels,existingPDF),14HTTPeach3100/3120.
Previewstopped/refusalverified;3100/API8001healthy. Native/mobile/compiledclient/
PDFpixelsremainunverified;buildawaitspromotion. No model/corpusprocessing/backend/
original/git/supervisorwrites. Fullqueue/humangatesremain;report20261111T190243Z.md.

## 2026-11-11T19:07:52Z — annotation task tabs

Fixed missing keyboard tab navigation: one tab stop, wrapping arrows/Home/End,
focusable panel; manual activation preserves current draft/filter during arrows.
4pre-fixfailures;125focused/1371fullpassed+2skip75files;lint/types/isolatedbuild/
restoredtypespassed.2GET-onlyRU/KKBFF checks each3100/3120 reuse synthetic tasks;
14HTTPeachpassed. No newlabels/tasks/scores/corpusprocessing/models. Owned3120
stopped130/refusalverified;3100/API8001healthy. Build.next-annotation-tabsawaits
promotion;native/mobile/compiledclient/PDFpixelsstillunverifiedafterprior denial.
Existingchangespreserved;no backend/original/git/supervisorwrites;fullqueue/
humangatesremain. Report20261111T190752Z.md. Nextdocument/roletransitionreview.

## 2026-11-11T19:11:14Z — annotation document-kind localization

Fixed raw contract/boq strings in annotation task rows; reused shared RU/KK
labels and safe unknown-kind fallback. 2 genuine pre-fix failures;127 focused /
1373 full passed+2 skipped;lint/types/isolatedbuild/restoredtypes passed.
2 GET-only existing-synthetic-task BFF checks each3100/3120 plus14 HTTP each
passed. No new labels/tasks/scores/models/corpus processing. Preview3120 stopped
130/ECONNREFUSED verified;3100/API8001 readiness200 preserved. Isolated build
.next-annotation-doc-kind awaits promotion. Native/mobile/compiled-client/PDF
pixels remain unverified after prior denial. Existing dirty work preserved;
full queue/human gates/21 originals remain;no GOAL_DONE. Report20261111T191114Z.md.
