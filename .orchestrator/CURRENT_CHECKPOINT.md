# Current checkpoint — A07 bound owning-job admission (partial)

## 20261113T185858Z

Added paired owner job/attempt identity to exact source/artifact/ledger bindings.
Source1.1.0 explicitly refuses old inputs without rewriting/replay. Current-state
guard locks job then latest attempt; cancellation, expired/reclaimed workers,
wrong document and other active jobs refuse. No dispatch or field/pointer writes.
424VLM and2741fullunit passed,1skip,2subtests;Ruff/format424files,mypy217src,
architecture1847imports passed.7PGtests collected only,notexecuted.8001ready503
DB/Redis/Qdrant unavailable,storageok;3100research200 preservedbuild snapshot.
Independent scoped review found no material issue. No services/servers/models/
APIwrites/corpus/original/raw/frozen/git/supervisor changes;dirtywork preserved.
A07dispatch/opt-in,atomicpublication,reviewed-state/approvedexecution andfullqueue/
human/21original/runtime/client gates remain;noGOAL_DONE. Evidencevar/vision-owner/.
Report:codex_reports/20261113T185858Z.md. Next:owning-job pre-dispatch and atomic append-only
result/job-pointer publication; PostgreSQL runtime proof awaits dependencies.

Prior checkpoint/history below.

# Current checkpoint — A07 persisted post-LLM snapshots (partial)

## 20261113T184835Z

Added faithful persisted rule/ocr/llm/vlm snapshots and guard integration; found
model values excluded from fallback schema,source-bound and unchanged. Typed
column residue refusal.17pre-fix failures (15missing adapter,2DTO);final400vision
passed;2710fullunit passed,1skip,2subtests before7finaltest-only additions. Ruff/
format423files,mypy217src,architecture1846imports passed.5PGtests collected only;
8001ready503dependencies unavailable,storageok;3100research200. No services/servers/
models/APIwrites/corpus/original/raw/frozen/git/supervisor mutations;dirtywork
preserved. A07owning-job/publication/reviewed-state integration/approved execution
and fullqueue/human/21original/runtime/client gates remain;noGOAL_DONE. Evidence:
var/vision-post-llm/. Report:codex_reports/20261113T184835Z.md. Next:owning job+attempt/
cancel/generation fences and atomic publication. This is post-LLM input support,
not model execution/quality.

Prior checkpoint/history below.

# Current checkpoint — A07 missing-state coherence (partial)

## 20261113T184208Z

Fixed VLM planning/executor accepting not_found snapshots with residual evidence or
normalized candidates.4pre-fix failures;367focused passed;2684fullunit passed,
1skip,2subtests (before final positive-control test);final90stage passed. Ruff/
format422files,mypy217src,architecture1846imports passed. Validation1.1.3 explicit;
old envelopes refused,never rewritten/replayed.8001ready503dependencies unavailable,
storageok;3100research200. No services/models/servers/APIwrites/corpus/original/raw/
frozen/git/supervisor mutations;pre-existing dirty work preserved. A07owning-job
publication/reviewed/post-LLM handling/approved execution and fullqueue/human/
21original/runtime/client gates remain;noGOAL_DONE. Evidence:var/vision-missing-state/.
Report:codex_reports/20261113T184208Z.md. Next: owning-job integration; these are input
safety checks,not VLM quality/product publication or PostgreSQL runtime proof.

Prior checkpoint/history below.

# Current checkpoint — A07 shared published generation selection (partial)

## 20261113T183653Z

Aligned annotation assisted/new-score and indexing/sweep readers with Analyzer,
validation and assistant's published job-pointer rule via db.published_runs.
Detached/failed/newer stored attempts cannot replace the current prediction;
new NULL jobs retain the prior result. Existing scores/pointers/artifacts unchanged.
17 pre-fix failures;32 actual-SQL SQLite cases;256 focused/2679 fullunit passed,
1 skip,2 subtests;Ruff/format422files,mypy217src,architecture1846imports passed.
38 integration tests collected only,including3newPG API/form/score/index-refusal
cases;8001ready503 dependencies unavailable/storageok;3100research200 snapshot.
Read-only review found no material issue. No services/servers/models/APIwrites/
corpus/original/raw/frozen/git/supervisor mutations;existingdirtywork preserved.
A07 owning-job/accepted-field publication,reviewed/post-LLM handling,approved
execution and fullqueue/human/21original/runtime/client gates remain;noGOAL_DONE.
Evidence:var/published-generation-consumers/. Report:codex_reports/20261113T183653Z.md.
Next: owning-job publication with fresh source/generation/attempt/review fencing;
PostgreSQL/runtime verification awaits dependencies. Conservative vision newest-run
refusal remains; coherent readers alone are not published VLM fields.

Prior checkpoint/history below.

# Current checkpoint — A07 published-generation admission fence (partial)

## 20261113T182948Z

Fixed vision admission accepting the newest stored run without checking the
published job pointer used by analyzer/validation/assistant. Shared-lock check
now requires both generation definitions to agree; no pointer repair/publication.
Six pre-fix failures;8 actual-SQL SQLite regressions,97focused/2647fullunit passed,
1skip,2subtests;Ruff/format419files,mypy216src,architecture1837imports passed.
Five PostgreSQL tests collected only;API8001ready503 dependencies unavailable,
storageok;3100research200. First interrupted full-suite log is NOT a pass; final
unit-final.log has the completed result. Read-only review found no material issue.
No services/servers/models/APIwrites/corpus/original/raw/frozen/git/supervisor
mutations;pre-existing dirty work preserved. A07 owning-job publication, coherent
consumer selection,reviewed/post-LLM handling and approved execution remain, plus
fullqueue/human/21original/runtime/client gates;noGOAL_DONE. Evidence:
var/vision-published-generation/. Report:codex_reports/20261113T182948Z.md.
Next: owning-job integration and consumer alignment; do not treat historical
receipts or this conservative refusal fence as published VLM fields.

Prior checkpoint/history below.

# Current checkpoint — A07 historical candidate receipts (partial)

## 20261113T132337Z

Added migration0022 and guarded names-only historical candidate admission receipts;
frozen return only after COMMIT, scoped metadata recovery after lost acknowledgement,
no write/model replay. Joint deep input snapshot. Read-only review identified current
generation consumer split (job pointer vs newest run); no detached run/pointer writes.
22newtests/89focused/2639fullunit passed,1skip,2subtests;Ruff/format419files,mypy216src,
architecture1837imports passed. SQL generated/singlehead0022,NOT applied;2PostgreSQL
tests collected only.API8001ready503dependenciesunavailable/storageok;3100research200.
No service/server/model/APIwrite/corpus/original/raw/frozen/git/supervisor mutations;
pre-existing dirty work preserved. Receipts are historical admission, NOT human approval
or product publication. A07owning-job/current-generation integration,reviewed/post-LLM
handling,approved execution and fullqueue/human/21original/runtime/client gates remain;
noGOAL_DONE. Evidence var/vision-candidate-acceptance/.
Report codex_reports/20261113T132337Z.md. Next: owning-job integration with coherent
current-run selection; all freshness guards must run again when consuming receipts.

Prior checkpoint/history below.

# Current checkpoint — A07 persisted evidence freshness (partial)

## 20261113T131039Z

Fixed value-only current-state admission ignoring changed field evidence; pre-fix
unexpected-evidence regression failed before correction. Explicit fresh eager
field/evidence/page loading, exact status/cardinality/document/page/span/source
checks; geometry uses PostgreSQL NUMERIC(10,2) rounding without source rewrite.
67focused/2617fullunit passed,1skip,2subtests;Ruff/format417files,mypy215src,
architecture1824imports passed.API8001ready503dependencies unavailable/storageok;
3100research200 snapshot. No PostgreSQL/browser/model-quality proof. No services/
servers/APIwrites/models/corpus/original/raw/frozen/git/supervisor mutations;
pre-existing dirty work preserved. A07accepted publication/receipt, reviewed/
post-LLM/owning-job integration and approved execution remain. Fullqueue/human/
21original/runtime/currentclient/worker gates remain;noGOAL_DONE. Evidence:
var/vision-evidence-admission/. Report:codex_reports/20261113T131039Z.md.
Next: accepted append-only publication from guarded candidates; real PostgreSQL
acceptance after service availability returns, then opt-in job integration.

Prior checkpoint/history below.

# Current checkpoint — A07 current-state admission transaction (partial)

## 20261113T130700Z

Added transaction-owned admission from registered attempts: PostgreSQL READ COMMITTED,
shared input lock, fresh project/document/latest generation/fields/reviews checks,
bounded original hash/size verification, then ledger/artifact revalidation. No accepted
field writes/jobs/models. Scoped read-only review caught initial project-FK/input-lock
deadlock; Project NO KEY UPDATE fixes source order, compiled regression added. Actual
PostgreSQL interleaving test collected only; runtime proof pending. Final46newguard/
2596fullunit passed,1skip,2subtests;Ruff/format417files,mypy215src,architecture1824imports
passed. API8001ready503dependencies unavailable/storageok;3100research200 snapshot.
No services/servers/models/APIwrites/corpus/original/raw/frozen/git/supervisor changes;
pre-existing dirty work preserved. A07accepted publication/receipt,reviewed/post-LLM/
owning-job integration and approved model execution remain. Fullqueue/human/21original/
runtime/currentclient/worker gates remain;noGOAL_DONE. Evidence var/vision-current-admission/.
Report codex_reports/20261113T130700Z.md. Next: accepted append-only publication from
guarded candidates without changing existing predictions; explicit review/post-LLM
handling, then opt-in jobs. PostgreSQL/runtime verification remains a separate gate.

Prior checkpoint/history below.

# Current checkpoint — A07 complete visible identifier evidence (partial)

## 20261113T125613Z

Fixed first-substring contract-number hits hiding later complete visible evidence
(5 pre-fix failures), dotted-component boundaries, literal-X mask collisions and
masked names inventing opposite roles (2 pre-fix failures). Full non-whitespace
character coverage and complete visible role context required; default text-LLM
behavior unchanged. Validation1.1.2 explicit; old attempts refused without rewrite
or replay. Final163stage/artifact and2550fullunit passed,1skip,2subtests;Ruff/format
414files,mypy214src,architecture1806imports passed. API8001ready503dependencies
unavailable/storageok;3100research200 snapshot only. No models/services/servers/
APIwrites/corpus/original/raw/frozen/git/supervisor changes;dirtywork preserved.
A07publication/jobs/approved actual execution,fullqueue/human/21original/runtime/
currentclient/worker gates remain;noGOAL_DONE. Evidence var/vision-number-coverage/.
Report:codex_reports/20261113T125613Z.md. Next: transactional publication fencing
from registered attempts, then opt-in job integration; actual model approval and
PostgreSQL/runtime verification stay separate requirements.

Prior checkpoint/history below.

# Current checkpoint — A07 party-role image-order guard (partial)

## 20261113T124854Z

Fixed unlabelled first crop/page hiding later explicit opposite party role.
Three pre-fix failures reproduced; guard now checks all independent supplied
crop views, preserving hidden-text exclusion and no cross-crop label binding.
RU/KK/order/page/positive controls; validation1.1.1 explicit, old envelopes
refused without rewrite/replay. Final147focused passed;2533fullunit passed,
1skip,2subtests (full collected before final extra version-refusal test, passed
in focused run). Ruff/format414files,mypy214src,architecture1806imports passed.
API8001ready503dependenciesunavailable/storageok;3100research200 snapshot.
No DB/browser/model-quality proof or services/models/APIwrites/corpus/original/
raw/frozen/git/supervisor changes;existingdirtywork preserved. A07publication/
jobs/approved actual execution,fullqueue/human/21original/runtime/currentclient/
worker gates remain;noGOAL_DONE. Evidence var/vision-role-order/.
Report:codex_reports/20261113T124854Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 crop-scoped validation correctness (partial)

## 20261113T124253Z

Fixed whole-page text affecting crop role/value resolution; independent per-crop
masked copies preserve original offsets/geometry. Read-only review found masking
created false numeric/date/duration boundaries; failing counterexamples reproduced
and fixed with complete original token/multiplier/grammar checks. Positive repeated
amount/date/duration evidence retained; mask text cannot become evidence. Explicit
artifact/validation1.1.0; old envelopes refused, never rewritten/replayed. Final60stage,
2521fullunit passed,1skip,2subtests;Ruff/format414files,mypy214src,architecture1806imports
passed. API8001ready503dependenciesunavailable/storageok;3100research200 snapshot.
No DB/browser/model-quality proof. No services/servers/models/APIwrites/corpus/original/
raw/frozen/git/supervisor changes initiated;dirtywork preserved. A07publication/jobs/
approved actual execution, fullqueue/human/21original/runtime/currentclient/worker
gates remain;noGOAL_DONE. Report:codex_reports/20261113T124253Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 trusted artifact references (partial)

## 20261113T123005Z

Added migration0021 append-only trusted artifact references; joined executor registers
exact key/hash/size/source/binding after storage in independent third transaction.
Claim+ledger+envelope verified; DB-backed reader revalidates success only. Failed or
uncertain registration retains raw evidence/consumed executor,no HTTP replay.27new
reference tests;303focused and2500fullunit passed,1skip,2subtests;Ruff/format414files,
mypy214src,architecture1804imports passed. SQL generated/singlehead0021,NOT applied;
3PostgreSQL tests collected only. API8001readiness503dependencies unavailable/storageok;
3100research200 snapshot. No services/servers/models/APIwrites/corpus/original/raw/frozen/
git/supervisor changes;pre-existing dirty work preserved. A07stillpartial: current
source/generation/field transactional publication,opt-injobs,approved actual model
execution. Fullqueue/human/21original/runtime/native/currentclient/worker gates remain;
noGOAL_DONE. Report:codex_reports/20261113T123005Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 permanent pre-HTTP admission (partial)

## 20261113T122306Z

Added migration0020 and permanent UUID claim committed before vision client/HTTP.
Conflicts/DB errors/uncertain claim COMMIT refuse without model call or replay;
claims survive failed result persistence and never auto-expire. Independent review
found historical result-ledger UUIDs lacked claims; fixed pre-HTTP legacy refusal,
with actual SQLite rollback regression.8new tests;443combined focused passed before
final additional historical SQLite test;final24executor passed. Ruff/format/mypy/
architecture passed;offline migrationSQL generated,NOT applied. PostgreSQL tests
collected only;API8001ready503database/Redis/Qdrant unavailable,storageok;3100research
200 snapshot. No models/services/servers/APIwrites/corpus/original/raw/frozen/git/
supervisor changes;pre-existing dirty work preserved. A07stillpartial: trusted artifact
reference/current source-generation-field transactional publication, opt-injobs and
approved model execution. Native/runtime/fullqueue/human/21original gates remain;
noGOAL_DONE. Report:codex_reports/20261113T122306Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 joined one-shot invocation (partial)

## 20261113T121521Z

Added LocalVisionAttempt: private deep input snapshot, explicit per-instance one-shot
HTTP→ledger→immutable artifact flow, owned client closure, no retry after uncertain
writes. Read-only subagent found malformed HTTP200 metadata leaking private input
through validation errors into ledger; five pre-fix failures reproduced and fixed
at the vision adapter boundary.16new tests;436focused passed in5.52s;Ruff/format
412files,mypy213src,architecture1788imports passed. Transactions mocked;no actual
model/DB execution or extraction publication. API8001readiness503(database/Redis/
Qdrant unavailable,storageok);ordinary3100research200 snapshot only. No services,
servers,models,APIwrites,web/promotion,corpus/original/raw/frozen/git/supervisor
mutations;pre-existing dirty work preserved. A07stillpartial: durable pre-HTTP claim
across instances/processes, trusted artifact reference + current source/generation/
field transactional publication, opt-injobs and approved actual model execution.
Native/runtime/fullqueue/human/21original gates remain;noGOAL_DONE.
Report:codex_reports/20261113T121521Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 ledger identity admission (partial)

## 20261113T120932Z

Added one-shot local vision ledger writer and successful-ledger/artifact join:
shared attempt UUID, exact config/project/source/generation/request/version binding;
refused/uncertain writes cannot replay through the writer. No product job invocation
or transactional extraction publication yet. Joined synthetic guard flow exposed
compatible-response metadata lost on artifact read; fixed subtype reconstruction
with exact envelope checks retained. 396 focused tests passed; Ruff/format410files,
mypy212src, architecture1774imports passed. PostgreSQL test collected only, NOT run.
API8001readiness503 database/Redis/Qdrant unavailable,storageok;3100research200.
No services/servers/models/APIwrites/web/promotion/corpus/original/raw/frozen/git/
supervisor mutations; pre-existing dirty work preserved. A07stillpartial: transactional
trusted artifact reference + current generation/source/field publication fencing,
opt-in jobs and approved actual model execution. Native/runtime/fullqueue/human/
21original gates remain;noGOAL_DONE. Report:codex_reports/20261113T120932Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 cooperative elapsed budget (partial)

## 20261113T070214Z

Fixed slow vision response trickles resetting per-read timeout: monotonic cumulative
budget checked after headers/every chunk/EOF, all statuses; private single ledger
failure, close/no retry.6pre-fix failures;7new synthetic cases;365focused passed.
Ruff/format407files,mypy211src,architecture1758imports passed. Cooperative check,
not active socket/process preemption; no model-quality claim. API8001readiness503
database/Redis/Qdrant unavailable,storageok;ordinary3100research200 snapshot only.
No services/servers/models/APIwrites/web/promotion/corpus/original/raw/frozen/git/
supervisor mutations; pre-existing dirty work preserved. A07stillpartial: trusted
ledger/artifact/source/generation transactional publication+opt-injobs+approved
actual model execution. Native/runtime/fullqueue/humangates/21originals remain;
noGOAL_DONE. Report:codex_reports/20261113T070214Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 bounded response transport (partial)

## 20261113T065805Z

Fixed vision HTTP response buffering before artifact limits: identity-only encoding,
validated Content-Length, cumulative1MiB streamed body cap, close on all exits;
shared text behavior/timeout ledger classification preserved.14pre-fix failures;
17new synthetic cases;358focused tests passed. Ruff/format407files,mypy211src,
architecture1757imports passed. No models/jobs/DBpublication. A07stillpartial:
transactional ledger/artifact/source/generation publication+opt-injobs+approved
actual model execution. API8001readiness503DB/Redis/Qdrant unavailable,storageok;
ordinary3100research200 snapshot only. No services/servers/models/APIwrites/web/
corpus/original/raw/frozen/git/supervisor mutations;dirtywork preserved. Native/
runtime/promotion/fullqueue/humangates/21originals remain;noGOAL_DONE.
Report:codex_reports/20261113T065805Z.md.

Prior checkpoint/history below.

# Current checkpoint — verified vision attempt reads (A07 partial)

## 20261113T064902Z

Added bounded single-snapshot artifact reads: trusted namespace/attempt/size/hash,
complete envelope/versions/config/source/geometry/fields, raw-answer revalidation;
stored candidates cannot bypass guards.46newsyntheticcases;319focusedpassed;
Ruff/format407files,mypy211src,architecture1757imports passed. No model/DB/job
publication; A07stillpartial: ledger+transactional generation/source publication,
opt-in invocation and approved actual model execution. API8001readiness503
DB/Redis/Qdrant unavailable,storageok;ordinary3100research200 snapshot only.
No services/servers/models/APIwrites/corpus/original/raw/frozen/git/supervisor
mutations; pre-existing dirty work preserved. Native/runtime/browser/promotion/
fullqueue/humanresearch/21originals gates remain;noGOAL_DONE.
Report:codex_reports/20261113T064902Z.md.

Prior checkpoint/history below.

# Current checkpoint — immutable vision attempts (A07 partial)

## 20261113T064342Z — immutable local vision attempt evidence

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

Prior checkpoint/history below.

# Current checkpoint — verified vision source snapshot (A07 partial)

## 20261113T063905Z

Added bounded single-byte-snapshot PDF preparation for A07: expected original hash,
project/document/generation identity, exact request/images, text geometry and current
fields bound by digest. Source replacement cannot mix image/text bytes; mutation or
changed generation refused. Private temporary copy cleaned on success/failure;
image-only/cropped answers remain unlocated. No model/provider/job/publication calls.
210 focused tests passed; Ruff/format405files, mypy210src, arch1743imports passed.
API8001 readiness503(database/Redis/Qdrant unavailable,storageok); ordinary3100
research200. No fresh browser/integration/current-release acceptance claimed.
A07 still partial: immutable raw/model/provenance persistence + transactional
publication fencing + opt-in job invocation, then approved real model execution.
No services/servers/models/corpus/original/raw/frozen/git/supervisor mutations;
pre-existing dirty work preserved. Fullqueue/human gates/21missing originals and
runtime/browser/promotion acceptance remain;no GOAL_DONE.
Report:codex_reports/20261113T063905Z.md.

Prior checkpoint/history below.

# Current checkpoint — A07 missing-field vision contracts (partial)

## 20261113T063429Z

Added pure missing-only contract request planner and typed bounded answer guards;
no provider/job invocation. Rejects stale/schema/type/numeric/role failures; exact
model strings retained, all candidates require review. Independent in-region
text/OCR geometry only; scanned answers stay unlocated. Fixed2intermediate
counterexamples (identifier substrings,found normalized-party identity).
188focused passed;Ruff/format403files,mypy209src,arch1727imports passed.
API8001still503dependencies unavailable/storageok;ordinary3100research200.
A07remains partial:raw/provenance/source binding/publication+opt-injobs next;
actual approved local model execution still open. No models/services/servers/API
writes/web/corpus/original/raw/frozen/git/supervisor mutations;dirtywork preserved.
Native/current-client/worker/fullqueue/human gates/21originals remain;noGOAL_DONE.
Report:codex_reports/20261113T063429Z.md;evidence:var/local-vision-stage/.

Prior checkpoint/history below.

# Current checkpoint — bounded local image protocol (A07 partial)

## 20261113T063004Z

Added bounded rotated PDF-region renderer and versioned local-only image adapter
through existing extraction ledger guard; no proxy/redirect/schema retry, no hosted
image billing. Independent review found tiny-region underflow/native errors;
2pre-fix regressions reproduced, fixed, plus thin-page guard. Final107focused tests
passed; Ruff/format400files, mypy207src, architecture1714imports passed. No model
execution/metrics or product job wiring; A07 remains partial. Protocol/limits/next
stage documented in docs/LOCAL_VISION_PROTOCOL.md. API8001still503dependencies
unavailable/storageok;ordinary3100research200. No integration/native/new-release
acceptance claimed. No services, models, web/promotion, real corpus, originals/raw/
frozen/git/supervisor mutations; existing dirty work preserved. Fullqueue/human
research gates/21originals/worker-runtime proof remain;noGOAL_DONE. Next: A07
missing-field stage+guards+provenance/publication, then opt-in job integration;
actual local vision model choice/execution requires approval. Report:
codex_reports/20261113T063004Z.md; evidence:var/local-vision-protocol/.

Prior checkpoint/history below.

# Current checkpoint — optional local OCR comparison (A08 partial)

## 20261113T061345Z

Added isolated synthetic comparison harness + optional explicit-local Paddle3
adapter in backend/scripts/compare_ocr.py; application engine unchanged. Fixed
shared preprocessing, per-repetition metrics/input/model hashes, line-only Paddle
evidence, no-overwrite outputs, network audit guard, process-group timeout cleanup.
59 focused OCR/harness tests passed; repository Ruff/format, mypy205src + script
passed; git diff check passed. Final one-page Tesseract synthetic diagnostic:
CER0.50%,6/7fields; Paddle unavailable/no metrics, expected exit1. No Paddle
installation/download/execution; A08 remains partial until approved real comparison.
API8001still503dependencies unavailable/storageok;3100research200. No services,
servers, backend/src, web, models, originals/raw/frozen/git/supervisor mutations;
existing dirty work preserved. Native/runtime/promotion/full queue/human gates/
21originals remain;noGOAL_DONE. Report:codex_reports/20261113T061345Z.md;
evidence:var/ocr-comparison/. Next: implementation A07/A09/A10/A12 or fresh ordinary
runtime acceptance after dependency restoration and coordinated client promotion.

Prior checkpoint/history below.

# Current checkpoint — finite queue source reconciliation

## 20261113T060408Z

Docs only: reconciled stale A01–A06/A11/A13 states with source/test paths in
ALL_TASKS_PLAN.md; linked existing synthetic demo from README. Source capability
is not fresh acceptance; A07–A10/A12 still need implementation.33relative links
and15source/test paths checked;14ordinary3100HTTP checks passed. API8001still503
(database/Redis/Qdrant unavailable,storageok); owner asked asynchronously to
resume manually paused Docker, answer pending. No services/APIwrites/model/git
mutations; existing dirty work preserved. No new suites/build or native/browser
acceptance claimed; latest .next-annotation-score-order awaits promotion.
Full queue/human gates/21originals/worker-runtime proof remain;noGOAL_DONE.
Report:codex_reports/20261113T060408Z.md;evidence:var/queue-reconciliation/.

Prior checkpoint/history below.

# Current checkpoint — late score-response ordering

## 20261113T055939Z

Fixed delayed score POST replacing a newer already-read score after failed GET.
Cache merge follows backend created_at DESC/id DESC, preserving microseconds;
known immutable IDs keep server order.12 pre-fix failures;76 focused/1859 full
web passed+2 skipped;lint/types/isolated build/final types and14 ordinary3100
HTTP checks passed. API8001 still503 database/Redis/Qdrant unavailable,storageok;
no services or API mutations. Build.next-annotation-score-order awaits promotion;
native/mobile/PDF/current-client acceptance remains open after prior Chrome
launch failure. Preserved existing dirty work and immutable data; no backend,
models,git or supervisor mutations. Fullqueue/human gates/21 originals/runtime
worker proof remain;no GOAL_DONE. Report:codex_reports/20261113T055939Z.md;
evidence:var/annotation-score-order/.

Prior checkpoint/history below.

# Current checkpoint — acknowledged task creation

## 20261113T054845Z — acknowledged task creation

Confirmed creation now immediately exposes the server-returned task link even
when list GET fails or remains pending. RU/KK status; no cache revival, inferred
identity or POST replay; lost POST responses never show success. Two pre-fix
failures; 70 focused and 1847 full web passed, 2 skipped; lint/types/isolated
build and 14 ordinary3100 HTTP checks passed. API8001 still503 dependencies
unavailable, storage ok; no services/API writes. Playwright failed at Chrome
launch SIGABRT/EPERM before page execution. Build .next-annotation-create-ack
awaits coordinated promotion; native/mobile/PDF/current-client acceptance open.
Preserved dirty work and immutable data; no backend/services/models/git/
supervisor mutations. Full queue/human gates/21 originals/runtime worker proof
remain; no GOAL_DONE. Report: codex_reports/20261113T054845Z.md;
evidence: var/annotation-create-ack/.

Prior checkpoint/history below.

# Current checkpoint — acknowledged annotation assignment recovery

## 20261113T054439Z — acknowledged annotation assignment recovery

Confirmed assignment responses now update only successful current-task cache
before GET; a failed follow-up read retains the workspace link and notice.
Existing roles/newer submitted state preserved; no failed/refused cache revival,
no POST replay.2pre-fix failures;66focused/1843fullweb+2skip;lint/types/isolated
build and14ordinary3100HTTPpass.API8001still503dependenciesunavailable,storageok;
no services/APIwrites. Playwright responsive test failed at Chrome launch SIGABRT
(cleanup EPERM),before page execution;native/mobile/PDF/newclient acceptance open.
Build.next-annotation-assignment-ack awaits coordinatedpromotion. Existingdirty
workpreserved;no backend/services/servers/models/corpus/original/raw/frozen/git/
supervisorchanges.Fullqueue/humangates/21originals/worker-runtimeproofremain;
noGOAL_DONE.Report:codex_reports/20261113T054439Z.md;
evidence var/annotation-assignment-ack/.

Prior checkpoint/history below.

# Current checkpoint — concurrent annotation assignment recovery

## 20261113T053740Z — concurrent annotation assignment recovery

Fixed definite409 role-taken/annotator-already-assigned leaving task roles stale.
GET current task only; pending fence/name/localized refusal retained; no POST
replay or new uncertainty claim. Failed GET recovers through existing Refresh.
8 pre-fix failures;56 focused/1833 fullweb passed+2skip;lint/types/isolatedbuild
and14ordinary3100HTTP passed. API8001still503dependenciesunavailable,storageok;
Chrome Computer Use access not approved; no actual API writes/native/mobile/PDF/
compiled-client acceptance. Build.next-annotation-assignment-conflict awaits
coordinatedpromotion. Existingdirtyworkpreserved;no backend/services/servers/
models/corpus/original/raw/frozen/git/supervisor changes. Fullqueue/humangates/
21originals/worker-runtimeproof remain;noGOAL_DONE. Report:20261113T053740Z.md;
evidence var/annotation-assignment-conflict/.

Prior checkpoint/history below.

# Current checkpoint — uncertain annotator assignment

## 20261113T053215Z — uncertain annotator assignment

Lost assignment responses now refresh only the current task via GET and show
persistent RU/KK uncertainty + GET-only Refresh. Per-document/role tracking;
other-role success cannot erase uncertainty; name/guards/read-refusal preserved.
12 pre-fix failures;24 focused and1825 fullweb passed+2skip;lint/types/isolated
build and14 ordinary3100HTTP passed. API8001still503dependenciesunavailable,
storageok;no service intervention/APIwrites. Playwright responsive attempt
failed at Chrome launch SIGABRT/EPERM before page execution;no native/mobile/
PDF acceptance. Build.next-annotation-assignment-loss awaits coordinatedpromotion.
Existingdirtyworkpreserved;no backend/services/servers/models/corpus/original/raw/
frozen/git/supervisor changes. Fullqueue/humangates/21originals/runtimeworkerproof
remain;noGOAL_DONE. Report:codex_reports/20261113T053215Z.md;
evidence var/annotation-assignment-response-loss/.

Prior checkpoint/history below.

# Current checkpoint — uncertain task creation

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

Prior checkpoint/history below.

# Current checkpoint — uncertain score publication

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

Prior checkpoint/history below.

# Current checkpoint — uncertain adjudication publication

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

Prior checkpoint/history below.

# Current checkpoint — repeated annotation response loss

## 20261113T051538Z — repeated annotation response loss

Fixed repeated lost responses overwriting an earlier possible committed head:
A confirmed -> B uncertain -> A uncertain now keeps the departure guard dirty
until acknowledgement. Bounded one divergent snapshot per unit; reverse-order
and confirmed-resolution RU/KK regressions.2pre-fix failures;28focused and
1769fullwebpassed+2skip;lint/types/isolatedbuildpass;14ordinary3100HTTPpassed
(corrected smoke default3101 refusal).API8001still503dependenciesunavailable,
storageok;no service intervention. Zero real label/task/score/upload/model
writes. Build.next-annotation-repeated-loss awaits coordinatedpromotion;
native/mobile/PDF/compiled-client acceptance remains open. Preserved existing
dirtywork;no backend/services/servers/corpus/original/raw/frozen/git/supervisor
changes.Fullqueue/humangates/21originals/worker-runtimeproofremain;noGOAL_DONE.
Report:codex_reports/20261113T051538Z.md;evidence var/annotation-repeated-response-loss/.

Prior checkpoint/history below.

# Current checkpoint — uncertain annotation writes

## 20261113T051046Z — uncertain annotation writes

Confirmed dependency503 cause read-only: Docker Desktop explicitly manually
paused; database/Redis/Qdrant unavailable, storageok. No service intervention.
Fixed first-response-loss annotation cache/retry safety: only attempted uncertain
units retained/locked, RU/KK notice, exact possible-write departure snapshots;
fresh reopen restores committed heads/submission state, current draft retained.
Removed false “nothing saved” statement after potentially partial writes.
4pre-fix failures;26final focused/1765fullwebpassed+2skipped; final lint/types/
isolatedbuildpassed;14ordinary3100HTTPchecks passed after build. Simulated
commit/response-loss only; zero real label/task/score/upload/model writes.
Build.next-annotation-uncertain-save awaits coordinated promotion. Native/mobile/
compiled-client/PDF acceptance unverified after prior browser refusal; fresh API
flows require Docker to leave manual pause. Existing dirty work preserved; no
backend/services/servers/corpus/original/raw/frozen/git/supervisor changes.
Full queue/human gates/21originals/runtime worker proof remain;noGOAL_DONE.
Report:codex_reports/20261113T051046Z.md; evidence var/annotation-uncertain-save/.

Prior checkpoint/history below.

# Current checkpoint — partial annotation save cache recovery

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

Prior checkpoint/history below.

# Current checkpoint — documentation evidence refresh

## 20261112T155054Z — documentation evidence refresh

Corrected README historical16failures vs recorded reprocess4zero; documented
implemented chat/BFF/archive/audit/packages/annotation and source migration0019.
Clarified shared-local-worker delay vs production topology; preserved research,
ACL/accuracy/runtime acceptance gates. REAL_DOCS_EVAL intro labels initial
baseline; historical numeric tables/raw snapshots unchanged.30relative links,
19revision files/single head0019,liveGET-onlyOpenAPI route checks passed;
14ordinary3100HTTPpassed;8001readiness200/allok snapshot. Docs only;no suites/
build/models/data/services/servers/git/supervisor mutations. Native Chrome
acceptance attempted through Computer Use: installed app access not approved;
no browser/PDF/mobile acceptance. Prior annotation build awaits promotion;
fullqueue/humangates/21originals/worker-runtime proof remain;noGOAL_DONE.
Report:codex_reports/20261112T155054Z.md; evidence var/readme-evidence-refresh/.

Prior checkpoint/history below.

# Current checkpoint — partially persisted annotation baseline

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

Prior checkpoint/history below.

# Current checkpoint — large annotation finalization response — 20261112T153857Z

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

Prior checkpoint/history below.

# Current checkpoint — large BoQ annotation saves — 20261112T153348Z

Fixed single-request2000-label ceiling blocking286-row BoQ forms. Sequential
bounded drafts/final portion; partial acknowledgements protect persisted rows,
retain unsaved values/errors/focus, RU/KK partial-save notice; explicit retry and
concurrent-submission stop.7 helper+2 large-form cases pass;1740fullweb+2skip;
lint/types/isolatedbuild pass. Actual BFF3100/API8001 synthetic proof:direct2002
request422;2000draft saved;last2refused;retry first2000saved0;final2saved2002.
One task/assignment,4002 artificial append-only labels;zero scores/uploads/models.
14ordinary3100HTTP pass;8001readiness200/allok snapshot. Build
.next-annotation-batches awaits coordinatedpromotion; native/mobile/compiled-
client/PDFpixels unverified following prior browser refusal. Existing dirty work
preserved; no backend/services/servers/real-corpus/original/raw/frozen/git/
supervisor mutations. Fullqueue/human gates/21originals/worker-isolation runtime
proof remain;noGOAL_DONE. Evidence var/annotation-batch-save/;report
codex_reports/20261112T153348Z.md.

Prior checkpoint/history below.

# Current checkpoint — rejected evidence page recovery — 20261112T152618Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation error ownership — 20261112T151820Z

Fixed metadata edits hiding rejected values, and value edits hiding invalid
PDF evidence pages. Errors/ARIA/summary now follow the edited part;6 pre-fix
failures,424 focused/1727 full web passed+2skipped;lint/types/isolatedbuild pass.
2 real synthetic BFF/API RU/KK invalid-date flows pass:2tasks/2assignments,
zero stored labels/scores/models.14 ordinary3100HTTP checks pass;8001 readiness
200/allok snapshot. Build.next-annotation-error-ownership awaits coordinated
promotion;native/mobile/compiled-client acceptance remains unverified following
prior browser denial. Existing dirty work preserved;no backend/services/servers/
models/corpus/original/raw/frozen/git/supervisor changes. Full queue, human gates,
21originals and worker-isolation runtime proof remain;noGOAL_DONE.
Report:codex_reports/20261112T151820Z.md.

Prior checkpoint/history below.

# Current checkpoint — corrected annotation rejection recovery — 20261112T151257Z

Fixed old structured422 response reappearing after editing the last rejected
annotation cell. Per-cell state now owns structured errors; unrelated errors
remain and fresh refusals reappear.4 pre-fix failures;1719 full web passed+2skip;
lint/types/isolatedbuild passed.2 real synthetic BFF/API RU/KK invalid-date flows
passed:2tasks/2assignments,zero labels/scores/models.14 ordinary3100HTTP passed;
8001 readiness200/allok snapshot. Build.next-annotation-corrected awaits
coordinated promotion;native/mobile/compiled-client acceptance remains unverified
following prior browser denial. Existing dirty work preserved;no servers/backend/
services/models/corpus/original/raw/frozen/git/supervisor changes. Fullqueue,
human gates/21originals/worker-isolation runtime proof remain;noGOAL_DONE.
Report:codex_reports/20261112T151257Z.md.

Prior checkpoint/history below.

# Current checkpoint — missing annotation decision recovery — 20261112T150820Z

Fixed unrelated missing-decision errors disappearing after cell metadata/value
edits and BoQ row addition/removal. Only corrected decisions/removed rows clear;
whitespace/comment/evidence retain gaps. Missing controls now link RU/KK
explanations, including empty-BoQ Add line.4 pre-fix failures;8 new regressions;
1715 full web passed+2 skipped;lint/types/isolated build passed.4 actual synthetic
BFF/API source-DOM checks passed;setup2tasks/2assignments,zero labels/scores/models;
14 ordinary3100 HTTP passed;8001 /health/ready200/allok snapshot. Initial wrong
/readyz404 corrected, evidence retained. Build.next-annotation-missing awaits
coordinated promotion;native/mobile/compiled-client acceptance remains unverified
after prior denial. Existing dirty work preserved;no servers/services/backend/
models/corpus/original/raw/frozen/git/supervisor changes. Full queue/human gates/
21 originals/worker-isolation runtime proof remain;noGOAL_DONE.
Report:codex_reports/20261112T150820Z.md.

Prior checkpoint/history below.

# Current checkpoint — adjudication required-error recovery — 20261112T150122Z

Fixed stale required-value/rationale messages after manual corrections, A/B
adoption and absence decisions. Message + aria-invalid + aria-describedby now
share current validity; unrelated/whitespace-only rationale stays rejected.
12 pre-fix failures;14 focused/1707 full web passed+2 skipped;lint/types/isolated
build passed;2 GET-only actual BFF/API synthetic source-DOM checks+14 ordinary
3100 HTTP passed;8001 readiness allok snapshot. Build
.next-adjudication-required awaits coordinated promotion. Existing dirty work
preserved;no servers/services/backend/models/labels/scores/corpus/original/raw/
frozen/git/supervisor changes. Native/mobile/compiled-client acceptance remains
unverified following prior denial. Fullqueue/humangates/21originals/worker-runtime
isolation proof remain;noGOAL_DONE.Report:codex_reports/20261112T150122Z.md.

Prior checkpoint/history below.

# Current checkpoint — cached refusal survives navigation — 20261112T145625Z

Fixed annotation scores reappearing/enabling Compute after401/403/404→503 and
task navigation. Shared refusal latch now follows Query cache lifetime via
WeakMap; client/cache identities isolate it, optional404 policy stays distinct,
401/403 apply to both policies, successful reads release it.6 pre-fix failures;
final1699fullwebpassed+2skipped;lint/types/isolatedbuildpassed;6GET-only actual
BFF/API source-DOM checks+14ordinary3100HTTPpassed;8001allok snapshot. Build
.next-access-refusal-remount awaits coordinated promotion. No servers/services/
backend/models/labels/scores/corpus/original/raw/frozen/git/supervisor changes;
existing dirty work preserved. Native/mobile/compiled-client acceptance remains
unverified following prior denial. Fullqueue/humangates/21originals/worker-runtime
isolation proof remain;noGOAL_DONE.Report:codex_reports/20261112T145625Z.md.

Prior checkpoint/history below.

# Current checkpoint — annotation late-score refusal race — 20261112T144825Z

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

Prior checkpoint/history below.

# Current checkpoint — local control starvation diagnosis — 20261112T144252Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation saved-score read recovery — 20261112T143918Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation publication cache coherence — 20261112T143450Z

Label writes and submitted-draft conflicts now invalidate task lists/detail,
disputes and agreement together with form refresh; adjudications also refresh
list progress. Historical scores unchanged; other-task caches isolated. Added
RU/KK not_present_decision label found in actual live agreement.2 pre-fix
failures;368 annotation/1663 full web passed+2 skipped before final copy
refinement;5 final targeted passed;final lint/types/isolated build passed.
2 final real BFF/API source-DOM RU/KK checks+14 HTTP3100 passed. Initial live
test count/DOM timing errors corrected;4 invocations created8 synthetic tasks,
16 assignments,112 artificial submitted labels, no scores or real-data writes.
API8001HTTP200 degraded/beatmissing;no intervention/root-cause claim. Build
.next-annotation-cache awaits coordinated promotion;native/mobile/compiled-client
acceptance,worker isolation runtime proof,heartbeat diagnosis,full queue,human
gates/21originals remain. Existing dirty work preserved;no servers/backend/
models/corpus/original/raw/frozen/git/supervisor changes. No GOAL_DONE.
Report:codex_reports/20261112T143450Z.md.

Prior checkpoint/history below.

# Current checkpoint — annotation protocol error localization — 20261112T142830Z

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

Prior checkpoint/history below.

# Current checkpoint — adjudicator-name error recovery — 20261112T142233Z

Shared adjudicator-name error now linked to input, clears on edit, preserves
raw/rationale; delegated card errors avoid stale duplicates.2 genuine pre-fix
failures;6 focused/1639 full web passed+2 skipped;lint/types/final lint/types and
isolated build passed.2 real BFF/API source-DOM RU/KK flows passed after fixing
remembered-name test isolation;14 ordinary3100 HTTP checks passed.API8001
HTTP200 degraded/beat missing,othersok;no intervention.Build
.next-annotation-adjudicator awaits coordinated promotion;generated config files
restored byte-for-byte.No servers/backend/models/corpus/original/raw/frozen/git/
supervisor changes;existing dirty work preserved.Native/mobile/compiled-client
acceptance,worker-isolation runtime proof,history limits,full queue,human gates
and21 missing originals remain.No GOAL_DONE.
Report:codex_reports/20261112T142233Z.md.

Prior checkpoint/history below.

# Current checkpoint — concurrent adjudication draft retention — 20261112T141628Z

Fixed successful dispute refresh silently deleting a local draft after another
arbiter resolves its unit. Dirty cards survive as read-only with RU/KK notice;
obsolete submissions are fenced, confirmed discard clears the local guard.
Returning units with changed A/B retain rationale and require basis review.
2 genuine pre-fix failures;355 focused /1639 full web passed+2 skipped;
final4 targeted passed after confirmation-copy refinement;lint/types/final
lint+types and final isolated build passed. Actual synthetic BFF/API concurrent
resolution:2 RU/KK checks passed, repeated after copy refinement (4 synthetic
tasks total,8 assignments,56 submitted synthetic labels,4 adjudications;no scores).
14 ordinary3100HTTP checks passed;8001 readiness HTTP200 degraded/beat missing,
other checks ok. No service intervention. Build.next-annotation-withdrawn awaits
coordinated promotion; source DOM acceptance does not prove compiled/native/mobile
behavior (prior browser denial not retried). Existing dirty work preserved;
no backend/services/servers/models/real corpus/original/raw/frozen/git/supervisor
changes. Worker isolation runtime proof,SPA history limits,full queue,human gates
and21 missing originals remain. No GOAL_DONE.
Report:codex_reports/20261112T141628Z.md.

Prior checkpoint/history below.

# Current checkpoint — SPA history draft protection — 20261112T090845Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation creation recovery — 20261112T090223Z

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

Prior checkpoint/history below.

# Current checkpoint — task-creation departure protection — 20261112T085741Z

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

Prior checkpoint/history below.

# Current checkpoint — adjudication server-value recovery — 20261112T085300Z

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

Prior checkpoint/history below.

# Current checkpoint — assignment name keyboard recovery — 20261112T084617Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation calendar validity — 20261112T084044Z

ISO-shaped impossible dates (2025-02-31, non-leap February29, invalid month/day/
year0) were accepted as product annotation labels. Added write-time calendar
validation for contract_date and DATE: deadlines; applies to draft/final and
adjudication. Shared/frozen normalisers and existing labels/results unchanged.
12 pre-fix failures;95 focused unit passed;2133 full backend unit passed+1 skip+
2 subtests;21 real isolated-PG annotation integration passed;Ruff/format/mypy205
pass.7 existing RU/KK UI error/focus tests +14 ordinary3100HTTP checks passed.
API8001 readiness allok inclbeat snapshot; earlier heartbeat cause remains open.
No services/servers/supervisor/model/corpus/original/raw/frozen/git writes;
existing dirty work preserved. Source API patch awaits coordinated promotion
with pending annotation changes; native/mobile/compiled-client acceptance still
unverified after prior browser denial. Runtime worker isolation proof/SPA history
protection/fullqueue/human gates/21 missing originals remain;noGOAL_DONE.
Report:codex_reports/20261112T084044Z.md.

Prior checkpoint/history below.

# Current checkpoint — exact annotation sample size — 20261112T083619Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation server-error keyboard recovery — 20261112T083124Z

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

Prior checkpoint/history below.

# Current checkpoint — shared departure consent — 20261112T082517Z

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

Prior checkpoint/history below.

# Current checkpoint — adjudication keyboard error recovery — 20261112T082002Z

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

Prior checkpoint/history below.

# Current checkpoint — adjudication departure protection — 20261112T081500Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation task tab retention — 20261112T080831Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation unsaved navigation — 20261112T080348Z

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

Prior checkpoint/history below.

# Current checkpoint — annotation keyboard recovery — 20261112T075808Z

## 20261112T075808Z — incomplete annotation keyboard recovery

Incomplete final submit now focuses first missing contract/BoQ unit; empty BoQ
focuses Add line.6 pre-fix failures;1569 full web passed+2 skipped;lint/types/
isolated build pass.2 GET-only existing-synthetic BFF/source-DOM checks+14HTTP3100
pass;8001 allok snapshot. New compiled-client/native/mobile behavior unverified
following prior browser denial. Build.next-annotation-focus awaits coordinated
promotion; no servers/backend/models/corpus/labels/scores/original/git/supervisor
writes. Existing dirty work preserved. Fullqueue/human gates/21originals/runtime
worker split proof remain; no GOAL_DONE. Report20261112T075808Z.md.

Prior checkpoint/history below.

# Current checkpoint — annotation blank-cell metadata — 20261112T075425Z

Fixed false draft-save success for new blank cells with comments/PDF evidence.
Localized RU/KK field errors + focus preserve metadata until explicit decision;
untouched blanks/whitespace comments still allow partial drafts.6 pre-fix failures;
8 new regressions;1563 full web passed+2 skipped;lint/types/isolated build pass.
2 actual BFF/API synthetic draft flows verify zero labels before value, then
stored comment+evidence;14 HTTP3100 checks pass.8001 all ok incl beat (snapshot,
prior intermittent liveness not resolved). No servers/models/backend/corpus/
original/raw/frozen/git/supervisor writes;pre-existing dirty work preserved.
Build .next-annotation-metadata awaits coordinated promotion;native/mobile/
compiled-client/PDF pixels remain unverified after prior denial. Full queue,
worker split/workload proof,human gates/21 originals remain;no GOAL_DONE.
Report20261112T075425Z.md. Prior checkpoint/history below.

# Current checkpoint — annotation unsaved changes — 20261112T075005Z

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

Prior checkpoint/history below.

# Current checkpoint — submitted-assignment draft guard — 20261112T074707Z

Changed drafts after submission now409/noappend under existing task/document lock;
no-op retries allowed, explicit final corrections preserved. RU/KK UI locks,
refreshes and labels failedGET draft unsaved.4truebackend/8webpre-fixfailures;
20realPGintegration+77unitpassed;1551fullwebpassed+2skip;lint/types/mypy205/Ruff/
isolatedbuildpass.4syntheticBFFcompatibilitychecks+14HTTP3100pass;8001allokinclbeat.
No services/models/corpus/productionlabels/original/raw/frozen/git/supervisorwrites;
pre-existingdirtyworkpreserved. Build.next-annotation-draft-guard awaits coordinated
API+webpromotion; native/mobile/compiledclient/PDFpixels remain unverified after
prior denial. Worker split/workloadproof/fullqueue/humangates/21originalsremain;
noGOAL_DONE.Report20261112T074707Z.md. Prior checkpoint/history below.

# Current checkpoint — annotation POST submission state — 20261112T073907Z

Fixed draft POST submitted=true ignored by UI after other-tab submission. POST
status now locks editor/PDF picking even with stale/failed GET; no false new-submit
or draft-save notice.8pre-fixfailures;8focusedpassed;1543fullwebpassed+2skip/76files;
lint/types/isolatedbuild/finaldiffcheckpass.4actualBFF/sourceDOMsyntheticchecks:
2GET-only+2empty-no-opdrafts returned201 saved[]/submittedtrue, simulated GETfailure;
independentGET verifies storedform unchanged.14HTTP3100pass;8001allok inclbeat.
No services/models/backend/corpus/labels/original/raw/frozen/git/supervisorwrites;
existingdirtyworkpreserved. Build.next-annotation-response awaits coordinated
API+web promotion; native/mobile/compiledclient/PDFpixels remain unverified after
prior denial. Worker split/workloadproof/fullqueue/humangates/21originalsremain;
noGOAL_DONE. Report20261112T073907Z.md. Prior checkpoint/history below.

# Current checkpoint — cleared annotation drafts — 20261112T073514Z

Fixed blanking saved labels falsely reporting draft-save success: RU/KK field
errors+focus require explicit replacement/absence/ambiguity. Successful POST
units persist across stale GET; BoQ saved-row removal stays locked. Failed writes
do not lock new units.6pre-fixfailures;10newregressions;final12focusedpassed;
1535fullpassed+2skip/76files;lint/types/isolatedbuild/finaldiffcheckpassed.
2actualBFF/API synthetic draft flows prove no blank POST and append-only explicit
absence;14HTTP3100pass;8001allok incl beat. No servers/models/backend/corpus/
original/raw/frozen/git/supervisor writes; existingdirtyworkpreserved. Build
.next-annotation-cleared awaits coordinated API+web promotion; prior native
browser denial respected, mobile/compiledclient/PDFpixels unverified. Runtime
worker split/workload proof/fullqueue/humangates/21originals remain;noGOAL_DONE.
Report20261112T073514Z.md. Prior checkpoint/history below.

# Current checkpoint — adjudication transaction basis — 20261112T072440Z

Closed source-level expected-basis race: required nullable A/B/prior decision IDs;
shared task/document row lock for assignment/label/adjudication through commit;
fresh comparison before status/append, stable409 incl changed-to-agreed case.
Web RU/KK retains rejected draft, refetches, requires explicit review even after
failed/identical refresh.4pre-fix failures;55focused;1521full+2skip before4extra
unchanged-refresh cases;final8targeted passed.77backendunit/14realPGintegration
passed (observed transaction blocking);Ruff/mypy205/lint/types/isolatedbuild pass.
2GET-onlysyntheticBFFsource checks+14HTTP3100 pass;final8001allok incl beat without
intervention (earlier missing beat still not resolved causally). No services/models/
productionDB/corpus/original/raw/frozen/git/supervisor changes;dirtywork preserved.
New API+web need coordinated promotion; .next-annotation-basis ready. Native/mobile/
compiledclient acceptance pending prior denial; old clients fail422 on new API.
Runtime split/workload verification/fullqueue/humangates/21originals remain;
noGOAL_DONE. Report20261112T072440Z.md. Prior checkpoint/history below.

# Current checkpoint — BoQ annotation row identity — 20261112T021521Z

Fixed rapid Add line events allocating duplicate p2:r1/cell identities. Local
synchronous reservation list shared with deletion; add/remove honor saved,
read-blocked and pending fences.2pre-fixfailures;4newRU/KKregressions;
1517fullpassed+2skip;lint/types/isolatedbuild/postbuildtypes/diffcheckpass.
2GET-onlyexisting-syntheticBFFsample checks+14HTTP3100passed. API8001HTTP200
**degraded/beatmissing**, othersok; no service changes. Build.next-annotation-
row-keys awaits coordinated promotion; native/mobile/compiledclient/PDFpixels
unverified after prior denial. No servers/backend/models/corpus/labels/original/
raw/frozen/git/supervisorwrites;pre-existingdirtyworkpreserved. Runtime control/
heavy split + workload verification, backendexpected-basisguard, fullqueue/
humangates/21originals remain; noGOAL_DONE. Report20261112T021521Z.md.
Prior history below.

# Current checkpoint — control-queue liveness diagnosis — 20261112T021116Z

Added bounded read-only Redis control/beat diagnostic + OPERATIONS guidance.
Actual shared-worker runtime: beat missing; control depth16, three oldest sampled
heartbeats173–233s expired; heavy tasks97.761/81.945s. Delayed control consumption
confirmed; host/scheduler contribution not excluded.28focusedtests passed; Ruff/
format/mypy/diffcheck passed; real CLI Redis reads passed. API8001HTTP200degraded,
otherchecksok. No service restart: active corpus jobs ongoing. Next coordinated
idle split into existing control/heavy workers (one beat), workload verification;
annotation promotion/native acceptance/backend expected-basis guard still open.
No backend/src/web/model/corpus/original/raw/frozen/git/supervisor writes;
pre-existing dirtywork preserved. Fullqueue/humangates/21originalsremain;
noGOAL_DONE. Report20261112T021116Z.md. Prior history below.

# Current checkpoint — annotation task creation serialization — 20261112T020702Z

Fixed duplicate task POSTs before pending render with synchronous form-local
ref + captured typed payload, held through POST/list refresh.6pre-fixfailures;
14focused/1513fullpassed+2skip;lint/types/isolatedbuild/finalchecks passed.
2actualBFF/API RU/KK synthetic task-creation flows prove one stored task after
three rapid submits;14HTTP3100pass. API8001HTTP200 **degraded/beatmissing**,
othersok; prior intermittent cause unresolved, no restart. Build.next-annotation-
create-guard awaits coordinated promotion; native/mobile/compiledclient/PDFpixels
unverified after prior denial. Existingdirtywork preserved; no servers/backend/
models/corpus/original/raw/frozen/git/supervisorwrites. Fullqueue/humangates/
21originalsremain;noGOAL_DONE. Next runtime heartbeat diagnosis/coordinated
promotion/browseracceptance; backendexpected-basisproposal remains open.
Report20261112T020702Z.md. Prior history below.

# Current checkpoint — annotation assignment serialization — 20261112T020159Z

Fixed rapid duplicate/conflicting assignment POSTs with shared synchronous task-
local guard + captured identity; held through POST/task refresh, released on
settlement.6pre-fixfailures;10focused/1507fullpassed+2skip;lint/types/isolatedbuild
pass.2actualBFF/API synthetic task/assignment flows prove exactly one assignment;
14HTTP3100pass. API8001ready HTTP200/allok incl beat; prior intermittent cause
unresolved, no restart. Build.next-annotation-assignment awaits promotion;
native/mobile/compiled-client/PDFpixels unverified after prior explicit denial.
No servers/models/backend/corpus/original/raw/frozen/git/supervisorwrites;existing
dirtywork preserved. Next coordinated runtime/browser acceptance; expected-basis
backend proposal remains open. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261112T020159Z.md. Prior history below.

# Current checkpoint — annotation label saves — 20261112T015732Z

Fixed rapid duplicate/conflicting draft/final label POSTs: shared synchronous
editor guard, captured payload, release after save+refresh or failure.8pre-fix
failures;10newregressions;14focused/1499fullpassed+2skip;lint/types/isolatedbuild
pass.2actualBFF/API synthetic task/assignment/draft flows prove one rapid save;
14HTTP3100pass. API8001HTTP200degraded/beatmissing, otherchecksok;no restart.
Build.next-annotation-save-guard awaits coordinated promotion; native/mobile/
compiled-client/PDFpixels unverified after prior denial. No servers/backend/
models/corpusprocessing/original/raw/frozen/git/supervisorwrites;dirtyworkpreserved.
Next coordinated runtime acceptance/heartbeat diagnosis;backend expected-basis
proposal remains open. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261112T015732Z.md. Prior history below.

# Current checkpoint — annotation score activation — 20261112T015434Z

Fixed duplicate score POST from same-batch activations using synchronous task-local
ref + captured method; releases after mutation/list refresh or failure.2pre-fix
failures;4new RU/KK regressions;1489fullpassed+2skip;lint/types/isolatedbuildpass.
2GET-only synthetic BFF/source-DOM score checks+14HTTP3100pass. API8001 HTTP200
but degraded/beatmissing twice, other checks ok; no restart/root-cause claim.
Build.next-annotation-score-guard awaits coordinated promotion; native/mobile/
compiledclient/PDFpixels unverified after prior denial. No servers/backend/models/
corpus/labels/scores/original/raw/frozen/git/supervisorwrites;dirtyworkpreserved.
Next runtime heartbeat diagnosis/coordinated acceptance; backend expected-basis
guard remains proposed. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261112T015434Z.md. Prior history below.

# Current checkpoint — annotation method labels — 20261112T014959Z

Localized method selector and unknown saved-method/group labels RU/KK; payloads/
saved metrics unchanged.2pre-fixfailures;1485fullpassed+2skip;lint/types/isolated
build pass;2GET-onlysynthetic BFF/source-DOM scorechecks+14HTTP3100 pass.
API8001initial degraded/beatmissing recovered to allok without restart. Logs show
received/discarded/successful heartbeat tasks; cause unproven,ps denied.
Build.next-annotation-method awaits coordinated promotion; native/mobile/compiled
client/PDFpixels remain unverified after prior denial. No servers/backend/models/
corpus/labels/scores/original/raw/frozen/git/supervisor writes;dirtyworkpreserved.
Next coordinated promotion/native acceptance; backend expected-basis guard remains
proposed. Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report014959Z.md.
Prior history below.

# Current checkpoint — annotation schema localization — 20261112T014505Z

Task list/detail/create now use shared localized versioned schema labels + safe
unknown fallback; KK Latin smeta corrected.2 pre-fix failures;1483fullpassed+
2skip;lint/types/isolatedbuild/finalchecks passed.2GET-only existing-synthetic
BFF/source-DOM checks +14HTTP3100 passed. API8001ready HTTP200 BUT degraded:
beat missing, other checks ok. ps denied; cause unresolved, no restart.
Build.next-annotation-schema awaits coordinated promotion; native/mobile/compiled
client/PDFpixels remain unverified after prior denial. No servers/models/corpus/
backend/labels/scores/original/raw/frozen/git/supervisor writes; existing dirtywork
preserved. Next beat-heartbeat diagnosis, coordinated promotion/native acceptance,
backend expected-basis guard. Fullqueue/humangates/21originals remain;noGOAL_DONE.
Report20261112T014505Z.md. Prior history below.

# Current checkpoint — annotation JSONL export — 20261112T014150Z

Wired existing export endpoint into task UI via BFF, exact response bytes/local
JSONL, RU/KK current-task/filter semantics, pending/error/retry, duplicate guard,
abort+late-result fence on navigation/refused read, URL cleanup.11focused/
1481fullpassed+2skip;lint/types/isolatedbuild/finalchecks passed.2GET-only existing
synthetic task-detail source-DOM/BFF export checks verify bytes+unchanged stored
scores;14HTTP3100 and API8001ready200. Native CUA Chrome selection explicitly
denied again; no bypass. Build.next-annotation-export awaits coordinated promotion;
compiledclient/native/mobile/download/PDFpixels unverified. No newtasks/labels/
scores/uploads/models/corpus/backend/original/raw/frozen/git/supervisor writes
or servers;pre-existingdirtywork preserved. Fullqueue/humangates/21originals
remain;noGOAL_DONE.Report20261112T014150Z.md. Next coordinated promotion/native
acceptance and backend-owner expected-basis guard proposed in013456Z report.
Do not reopen closed corpus/identity/supervisor audits. History below.

# Current checkpoint — annotation adjudication basis — 20261112T013456Z

Fixed received A/B corrections leaving old adjudication drafts sendable. Label
IDs now fence submit until explicit review; draft/rationale retained, old value/
evidence cleared on review, keyboard focus restored.4 pre-fix failures;297focused/
1470fullpassed+2skipped;lint/types/isolatedbuild/finalchecks passed.2GET-only
existing-synthetic BFF/source-DOM checks+14HTTP3100;API8001ready200. No newtasks/
labels/scores/uploads, servers/models/corpus/backend/original/raw/frozen/git/
supervisorwrites. Pre-existing dirtywork preserved. Build.next-annotation-dispute-
version awaits coordinated promotion; native/mobile/compiledclient/PDFpixels
remain unverified after prior denial. Server expected-basis transaction guard
still needed for corrections after last GET; precise backend proposal in report.
Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261112T013456Z.md.
Next: backend-owner version-guard coordination and ordinary native acceptance
when available; do not reopen closed corpus/identity/supervisor audits. History below.

# Current checkpoint — dispute PDF form isolation — 20261112T012856Z

Fixed nested PDF/adjudication forms: PDF page submit could POST a ready decision.
Both RU/KK pre-fix cases reproduced unwanted POST; now sibling forms.289focused/
1462fullpassed+2skipped;2additional actual-PdfViewer integrationspassed;lint/types/
isolatedbuild/postbuildchecks passed.2GET-only existing-synthetic actualBFF/source
DOM checks+14HTTP3100passed;API8001ready200. No newtasks/labels/scores/uploads,
servers/models/corpus/backend/original/raw/frozen/git/supervisor writes. Existing
dirtywork preserved. Build.next-annotation-dispute-forms awaits coordinated
promotion;native/mobile/compiled-client/PDFpixels remain unverified after prior
browser denial. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261112T012856Z.md. Next coordinated promotion/native acceptance when
available;continue finite spec review without repeating closed audits. History below.

# Current checkpoint — annotation dispute PDF sources — 20261112T012443Z

Disputes now open saved A/B page+bbox in lazy original-only PDF viewer; viewing
preserves decision/rationale, no extraction reads. Metadata refusal hides cached
PDF through failed retry.2pre-fixfailures;287focused/1460fullpassed+2skipped;
lint/types/isolatedbuild/postbuildtypes/diffcheckpass.2GET-only existing-synthetic
realBFF checks use actual original download/blob cleanup (PDFpaint simulated);
14HTTP3100pass;API8001ready200. No newtasks/labels/scores/uploads/models/corpus/
backend/original/raw/frozen/git/supervisorwrites or servers. Prior dirtywork
preserved. Build.next-annotation-dispute-source awaits coordinated promotion;
native/mobile/compiledclient/PDFpixels remain unverified after prior browser
denial. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261112T012443Z.md. Next coordinated promotion/native acceptance when
available;continue finite remaining spec review without reopening closed audits.
Prior history follows.

# Current checkpoint — annotation PDF edit availability — 20261112T012018Z

PDF picking now disabled during saves/after submission; viewer drops old gesture
and preview across disable→enable.8 pre-fix failures;277focused/1450fullpassed+
2skipped;lint/types/isolatedbuild/postbuildtypes/diffcheckpassed.2GET-onlyexisting
syntheticBFF/source-DOMchecks+14HTTP3100;API8001ready200. No tasks/labels/scores/
uploads/models/corpus/backend/original/raw/frozen/git/supervisorwrites or servers.
Existingdirtyworkpreserved. Build.next-annotation-pick-lock awaits coordinated
promotion; native/mobile/compiled-client/PDFpixels remain unverified after prior
explicit browser denial. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261112T012018Z.md. Next coordinated promotion/ordinary annotation browser acceptance
when available; continue finite spec review without reopening closed audits.
Prior history follows.

# Current checkpoint — annotation saved metric scope — 20261112T011428Z

Added missing stored accuracy + Wilson95%CI, saved method filter and excluded-doc
count in RU/KK. Snapshot attribution stays independent of next-request controls;
zero/null/missing CI explicit; no frontend recomputation.4 pre-fix failures;
196focused/1446fullpassed+2skipped;lint/types/isolatedbuild/postbuildtypes/diffcheck
passed.2GET-only synthetic actualBFF/source-DOM checks+14HTTP3100;API8001ready200.
No newtasks/labels/scores/uploads, servers/service/backend/model/corpus/original/
raw/frozen/git/supervisor writes. Existingdirtywork preserved. Build
.next-annotation-metric-context awaits coordinated promotion; native/mobile/
compiled-client/PDFpixels unverified after prior browser denial. Fullqueue/human
gates/21originals remain;noGOAL_DONE.Report20261112T011428Z.md.
Next coordinated promotion/ordinary annotation browser acceptance when available;
continue remaining spec review without repeating closed audits. Prior history follows.

# Current checkpoint — annotation gesture unit ownership — 20261112T010839Z

Fixed in-flight PDF gesture and preview crossing active field/BoQ-cell changes;
A→B→A also cancels.3 pre-fix failures;5 new cases,252 focused/1442 full passed+
2 skipped;lint/types/isolatedbuild/postbuildtypes/diffcheck pass.14 ordinary3100
HTTPchecks+API8001ready200. No servers/service/backend/corpus/models/labels/
original/git/supervisor writes;existing dirtywork preserved. Isolated build
.next-annotation-unit awaits coordinated promotion; native/mobile/compiled-client/
PDFpixels remain unverified after prior explicit browser denial. Full queue,
human gates and21missing originals remain;noGOAL_DONE.Report20261112T010839Z.md.
Next coordinated promotion/native annotation acceptance when available; review
remaining finite scope without repeating closed audits. Prior history follows.

# Current checkpoint — annotation zero-area PDF evidence — 20261112T010420Z

Fixed vertical/horizontal/edge-clamped/rounded PDF drags creating unusable
zero-area bbox; these now attach page-only evidence.4 pre-fix failures;
247 focused/1437 full passed+2 skipped;lint/types/isolatedbuild/postbuildtypes/
diffcheck passed.14 ordinary3100HTTP checks+API8001ready200. Existing dirty work
preserved;no services/backend/corpus/models/labels/original/git/supervisorwrites.
Build.next-annotation-zero-area awaits coordinated promotion;native/mobile/
compiled-client/PDFpixels remain unverified after prior explicit browser denial.
Fullqueue/humangates/21originals remain;noGOAL_DONE.Report20261112T010420Z.md.
Next coordinated promotion/native annotation acceptance when available; do not
repeat closed corpus/identity audits. Prior checkpoint/history retained below.

# Current checkpoint — annotation PDF gesture ownership — 20261112T010002Z

Fixed stale PDF drags crossing page/zoom/resize paint boundaries; pointer identity
and lost-capture cancellation prevent wrong evidence.3 pre-fix failures;242focused
before final pointer test;1433fullpassed+2skip/75files;extra pointer regression
passed;lint/types/isolated.next-annotation-dragbuild/postbuildchecks passed.
14ordinary3100HTTPchecks+annotationroute/API8001ready200. No servers/restarts,
models/corpus/labels/backend/original/raw/frozen/git/supervisorwrites;pre-existing
and concurrent backend edits preserved. Build awaits coordinated promotion;
native/mobile/compiled-client/PDFpixels remain unverified after prior denial.
Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261112T010002Z.md.
Next coordinated promotion/native annotation acceptance when available; review
remaining full scope without repeating closed corpus/identity audits. History below.

# Current checkpoint — annotation visible-page attachment — 20261112T005625Z

Fixed current-page evidence attachment before PDF load/during navigation or paint
failure. Viewer reports painted page or null; workspace disables/guards attachment
until ready, preserves saved evidence.4 pre-fix failures;239 final focused passed;
full1427passed+2skip before final2integrationtests;lint/types/isolatedbuild and
postbuildlint/types passed.6 GET-only synthetic realBFF/source-DOM checks+14HTTP
ordinary3100 passed;8001ready200. No newtasks/labels/scores/uploads/models/corpus/
backend/original/raw/frozen/git/supervisor writes or servers;dirtyworkpreserved.
Build.next-annotation-page-ready awaits coordinated promotion. Native/mobile/
compiled-client/PDFpixels remain unverified after prior explicit browser denial.
Fullqueue/humangates/21historicaloriginals remain;noGOAL_DONE.Report20261112T005625Z.md.
Next coordinated promotion/native annotation acceptance when available; avoid
repeating closed corpus/identity audits. Prior checkpoint/history unchanged below.

# Current checkpoint — annotation sampled-page navigation — 20261112T005127Z

Fixed BoQ viewer starting on page1 outside sample and missing direct sample
navigation. First sampled page now initial target; RU/KK keyboard-focusable
shortcuts remain available after submission and support repeated navigation.
4 pre-fix failures;233 focused/1423 full passed+2 skipped;lint/types/isolated
.next-annotation-sample build/post-build types/diffcheck passed.2 GET-only real
BFF/source-DOM checks on existing synthetic one-page sample; unit cases cover
[2,4].14 ordinary3100HTTP checks +8001ready200. No new tasks/labels/scores/uploads,
models/corpus/backend/original/raw/frozen/git/supervisor writes or servers.
Pre-existing dirty work preserved. Build awaits coordinated promotion; native/
mobile/compiled-client/PDFpixels remain unverified after prior explicit denial.
Fullqueue/humangates/21 historical originals remain;noGOAL_DONE.
Report20261112T005127Z.md. Next coordinated promotion/native annotation acceptance
when available, then remaining finite scope;do not repeat closed corpus/identity audits.
Prior checkpoint/history follows unchanged.

# Current checkpoint — annotation identity review — 20261112T004736Z

Closed scoped task/document/annotator/role transition review: eight RU/KK cached-
destination + delayed-save counterexamples pass existing source; no app defect.
172 focused tests / 2 files passed; 2 real-BFF GET-only A→B→A checks pass on3100
with actual original hook (one download/blob URL, revoke on unmount), PDF paint
simulated. lint/types/isolated .next-annotation-identity build/diffcheck pass;
generated configs restored exactly. No full-suite rerun for unchanged app source.
Only tests/smoke config/reports added; all pre-existing dirty work retained.
No preview/server restart, model/corpus/backend/original/raw/frozen/git/supervisor
writes; no new tasks/labels/scores/uploads. Ordinary3100/API8001ready200.
Native/mobile/compiled-client/PDFpixels remain unverified after prior explicit
browser denial; next actual annotation acceptance when authorized, remaining
spec acceptance audit. Do not repeat closed identity/refresh or corpus checks.
Full queue/human gates/21 historical originals remain; no GOAL_DONE.
Report20261112T004736Z.md. Prior checkpoint/history follows unchanged.

# Current checkpoint — annotation create project ownership — 20261112T004307Z

Pinned form project on validated submit: external workspace changes during POST
can no longer display a different project/document set or misdirect a retry draft.
4 pre-fix failures;161 focused/1411 full passed+2 skipped;lint/types/isolatedbuild/
final lint+types passed.4 GET-backed source-DOM RU/KK checks each3100/3120;
POST/503 injected client-side, no actual new tasks.14 HTTP each3100/3120passed.
First3120livecheck interrupted by owner continuation, not counted; final rerun
4passed. Owned3120stopped130/ConnectionRefusedverified;3100/API8001returned200.
Build.next-annotation-create-project awaits coordinated promotion;native/mobile/
compiledclient/PDFpixelsremainunverified afterprior denial. Dirtyworkpreserved;
no backend/model/corpus/original/raw/frozen/git/supervisorwrites or newlabels/
scores/uploads. Fullqueue/humangates/21missingoriginalsremain;noGOAL_DONE.
Report20261112T004307Z.md. Nextworkspace document/role/annotator transitions;native
acceptancewhenavailable. Do not repeat completed corpusprocessing/greenchecks.

# Current checkpoint — annotation create pending request — 20261111T193915Z

Create task now locks settings/documents/actions while POST/invalidation is
pending; localized saving status+aria-busy.4 pre-fix failures;157focused/
1407fullpassed+2skip;lint/types/isolatedbuild/finaltypespassed.2GET-onlysynthetic
BFF/source-DOM RU/KKchecks each3100/3120+14HTTPeachpassed;no livePOST this iteration.
Owned3120stopped130/ConnectionRefusedverified;3100/API8001returned200. Build
.next-annotation-create-pending awaits coordinated promotion;native/mobile/
compiledclient/PDFpixels remainunverified afterprior denial. No tasks/labels/
scores/uploads/models/corpus/backend/git/supervisorwrites;dirtyworkpreserved.
Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261111T193915Z.md.
Nextdocument/roletransitions and defaultprojectchange duringcreate;nativeacceptance
whenallowed;do not repeat corpusprocessing.

# Current checkpoint — annotation task creation read fence — 2026-11-11T19:34:38Z

Fixed cached document selections submitting after list GET401/403/404/503.
CreateTask button+submit guarded; refusal persists through503 until successful
GET; selection/name retained.8pre-fixfailures;153focused/1403fullpass+2skip;
lint/types/isolatedbuild/finaltypespassed.2GET-onlysyntheticBFFRU/KKchecks each
3100/3120+14HTTPeachpassed. No tasks/labels/scores/uploads/models/corpus writes.
Owned3120stopped130/refusalverified;3100/API8001ready200. Build
.next-annotation-create awaits coordinated promotion;native/mobile/compiledclient/
PDFpixelsremainunverifiedafterprior denial. Pre-existingdirtyworkpreserved;
no backend/git/supervisorwrites. Fullqueue/humangates/21originalsremain;
noGOAL_DONE.Report20261111T193438Z.md. Nextdocument/roletransitions,
pending-create edits/nativeacceptance;do not repeat corpusprocessing.

# Current checkpoint — annotation PDF source bounds — 2026-11-11T19:30:59Z

Fixed saved annotation bbox dropped by evidence links. Full evidence now drives
PDF source navigation; loaded-original dimensions supply scaling without blind
extraction reads.6pre-fixfailures;203focused/1395fullpass+2skip;lint/types/isolated
build passed.2GET-onlyexisting-syntheticBFF RU/KKchecks each3100/3120+14HTTPeach;
PDFpaintmocked. Zero labels/tasks/uploads/scores/models/corpusprocessing writes.
Owned3120stopped130/refusalverified;3100/API8001ready200. Build.next-annotation-bbox
awaitspromotion;native/mobile/compiledclient/pixelsremainunverifiedafterprior
denial. Pre-existingdirtyworkpreserved;no backend/git/supervisorwrites. Fullqueue/
humangates/21originalsremain;noGOAL_DONE.Report20261111T193059Z.md.
Nextdocument/roletransitioncounterexamples/nativeacceptancewhenallowed.

# Current checkpoint — submitted annotation snapshot — 2026-11-11T19:26:07Z

Fixed successful form GET marking stale unsaved values/evidence as submitted.
Editor key includes submitted label IDs; editable drafts retain state; server
submission/corrections load authoritative snapshots.4pre-fixfailures;145focused/
1391fullpassed+2skip;lint/types/isolatedbuild/finaltypespassed.2GET-onlyrealBFF
RU/KKchecks each3100/3120 with simulated old draft cache then real submitted
GET;14HTTPeachpassed. No new tasks/labels/uploads/scores/models/corpusprocessing.
Owned3120stopped130/refusalverified;3100/API8001healthy. Build
.next-annotation-submitted-refresh awaits promotion. Native/mobile/compiledclient/
PDFpixelsremainunverifiedafterprior denial. Pre-existingdirtyworkpreserved;
no backend/git/supervisorwrites. Fullqueue/humangates/21originalsremain;
noGOAL_DONE.Report20261111T192607Z.md. Nextdocument/roletransitions/native
acceptance;do not repeat completed corpusprocessing or unchangedgreenchecks.

# Current checkpoint — submitted annotation sources — 2026-11-11T19:21:51Z

Fixed submitted contract evidence buttons disabled by fieldset and BoQ missing
read-only evidence navigation. Shared localized read-only list, field/line/page
accessible names; edits remain locked.4pre-fixfailures;141focused/1387fullpassed+
2skip;lint/types/isolatedbuild/restoredtypespassed.2GET-onlyrealBFFRU/KKchecks
on existing synthetic submitted labels each3100/3120;14HTTPeachpassed;2original
recoverychecks3100passed. Zero new labels/tasks/scores/uploads/models/corpus
processing. Preview3120stopped130/refusalverified;3100/API8001healthy. Isolated
.next-annotation-submitted-evidence awaits promotion;native/mobile/compiledclient/
PDFpixelsremainunverifiedafterprior denial. Pre-existingdirtyworkpreserved;
no backend/git/supervisorwrites. Fullqueue/humangates/21originalsremain;
noGOAL_DONE.Report20261111T192151Z.md. Nextdocument/roletransitions and native
annotationacceptance;do not repeat corpusprocessing or green unchangedchecks.

# Current checkpoint — annotation original metadata — 2026-11-11T19:16:29Z

Fixed initial original GET503 endless loading/no retry and cached filename/PDF/
editor surviving401/403/404. Refusal remains through503 until success; source
is disconnected. Cached transient failure preserves draft/evidence/focus with
RU/KKnotice+save fence.8pre-fixfailures;10newregressions;137focused/1383fullpassed+
2skip;lint/types/isolatedbuild/restoredtypespassed.2GET-onlyrealBFFRU/KKchecks
on existing synthetic data each3100/3120+14HTTPeachpassed. No new labels/tasks/
scores/models/corpusprocessing. Preview3120stopped130/refusalverified;3100/API8001
healthy. Build.next-annotation-originalawaitspromotion;native/mobile/compiledclient/
PDFpixelsremainunverifiedafterprior denial. Pre-existingdirtyworkpreserved;
orchestratorindependentlycommittede5d110a;noCodexgit/backend/supervisorwrites.
Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261111T191629Z.md.
Nextdocument/roletransitions/nativeacceptance;do not repeat corpusprocessing.

# Current checkpoint — annotation document-kind localization — 2026-11-11T19:11:14Z

Fixed raw contract/boq strings in annotation task rows; reused shared RU/KK
labels and safe unknown-kind fallback. 2 genuine pre-fix failures;127 focused /
1373 full passed+2 skipped;lint/types/isolatedbuild/restoredtypes passed.
2 GET-only existing-synthetic-task BFF checks each3100/3120 plus14 HTTP each
passed. No new labels/tasks/scores/models/corpus processing. Preview3120 stopped
130/ECONNREFUSED verified;3100/API8001 readiness200 preserved. Isolated build
.next-annotation-doc-kind awaits promotion. Native/mobile/compiled-client/PDF
pixels remain unverified after prior denial. Existing dirty work preserved;
full queue/human gates/21 originals remain;no GOAL_DONE. Report20261111T191114Z.md.

Next document/role transition counterexamples and native acceptance when available;
do not duplicate corpus processing. Logs web/.smoke/annotation-doc-kind-*.

# Current checkpoint — annotation task tab keyboard — 2026-11-11T19:07:52Z

Fixed task tabs missing roving focus/ArrowLeft+Right/Home+End and focusable
panel; manual activation retains current draft/filter on arrow navigation.
4 pre-fix failures;125 focused/1371 full passed+2 skipped75files;lint/types/
isolated .next-annotation-tabs build/restoredtypes passed. GET-only existing
synthetic-task BFF RU/KK checks2 each3100/3120;14HTTPeach passed. No new tasks/
labels/scores/model/corpus processing. Owned3120 stoppedCtrl-C130/refusalverified;
3100/API8001readiness200 preserved. Buildawaitspromotion;native/mobile/compiled
client/PDFpixels remainunverified following prior explicit browser denial.
Existingdirtychangespreserved;no backend/original/raw/frozen/git/supervisorwrites.
Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261111T190752Z.md;
logsweb/.smoke/annotation-tabs-*. Nextdocument/roletransitioncounterexamples and
nativeacceptancewhenavailable;no repeat corpusprocessing/greenchecks.

# Current checkpoint — annotation Shift+Enter — 2026-11-11T19:02:43Z

Fixed Shift+Enter falling through native cell/form behavior; now moves up and
prevents default, including first-row boundary. RU/KK hints;4pre-fixfailures,
121focused/1361fullpassed+2skipped74files;lint/types/isolatedbuild/restoredtypespass.
4realBFFRU/KKsource-DOMchecks across3100/3120 append4blindsyntheticdrafttasks/
12labels on existingPDF.14HTTPeachpass. Owned3120stopped130/ECONNREFUSEDverified;
3100/API8001readiness200. Build.next-annotation-shift-enterawaitspromotion.
Native/mobile/compiledclient/PDFpixels remainunverified followingpriorCUAdenial.
Concurrentbackendchangespreserved;no backend/model/corpusprocessing/original/
raw/frozen/git/supervisorwrites. Fullqueue/humangates/21originalsremain;
noGOAL_DONE. Report20261111T190243Z.md;logsweb/.smoke/annotation-shift-enter-*.
Nextdocument/roletransitioncounterexamples/nativeacceptancewhenallowed.

# Current checkpoint — annotation control evidence — 2026-11-11T18:58:59Z

Fixed PDF picks overwriting previous field after moving to another flag/comment.
Contract/BoQ focus capture and explicit flag activation select owning unit; row
comments select row_kind.8pre-fixfailures;117focused/1357fullpassed+2skip74files;
lint/types/isolatedbuild/restoredtypespass.4realBFFRU/KKchecks across3100/3120
append4blindsynthetictasks/4drafts/12labels on existingPDF,no models/processing.
Corpus initially38pass/2fail: historical finding line absent from newer extraction;
harness now pins BoQ GET to validation input_manifest and checks run identity;
40GET-onlychecks pass.14HTTPeach+8annotationrouteshellspass. Owned3120stopped130,
ECONNREFUSEDverified;3100/API8001remain200. Build.next-annotation-control awaits
promotion. CUA exact Chrome path explicitly not approved;no bypass.Native/mobile/
compiledclient/PDFpixels remainunverified. No backend/model/corpusprocessing/
original/raw/frozen/git/supervisorwrites;prior dirty work preserved.Fullqueue/
humangates/21originalsremain;noGOAL_DONE.Report20261111T185859Z.md;logsweb/.smoke/
annotation-control-*. Next document/role transition counterexamples/nativeacceptance.

# Current checkpoint — annotation task-detail refresh — 2026-11-11T18:51:40Z

Latest handoff assigns annotation review. Fixed task GET transient failure losing
unsaved name/filter/focus, adjudication draft and metric filter. RU/KK notice/retry;
assignment/adjudication/score writes fenced until successful task GET.401/403/404
hides cached content through503 until same-query success.12new regressions;
109focused/1349fullpassed+2skipped74files;lint/types/isolatedbuild/restoredtypespass.
2RU/KKGET-onlyrealBFF checks each3100/3120;existing synthetic tasks reused,zero
new tasks/labels/scores.40GET-onlycorpuschecks+14HTTPeachordinary/preview+
8annotationrouteshellspass. Owned3120stopped130/ECONNREFUSEDverified;3100/API8001
remain200. Build.next-annotation-task-refresh awaits promotion. Native/mobile/
actualkeyboard/compiledclient/PDFpixels unverified after priorChromeEPERM.
No backend/model/corpusprocessing/original/raw/frozen/git/supervisorwrites;
existingdirtyworkpreserved. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261111T185140Z.md;logsweb/.smoke/annotation-task-refresh-*.
Next annotation document/role transitions + tab keyboard behavior/native acceptance.

# Current checkpoint — annotation adjudication refresh — 2026-11-11T18:46:09Z

Latest handoff assigns annotation review. Fixed transient dispute GET losing
rationale/value/evidence/focus; RU/KK notice, submission fenced until success.
Refusal401/403/404hides cache through503 until successful same-query GET.
Confirmed POST locks card despite failed/list-still-stale refresh.4pre-fixfailures;
97focused/1337fullpassed+2skipped74files;lint/types/isolatedbuild/restoredtypespass.
2realBFF+DOMRU/KK checks append2blindsynthetictasks/4submissions/2decisions on
existing PDF. No corpusprocessing/models/accuracyclaim.40GET-onlycorpuschecks+
14HTTPeachordinary/preview+8annotationrouteshellspass. Owned3120stopped130;
ECONNREFUSEDverified;3100/API8001readiness200preserved. Isolated build
.next-annotation-disputes-refresh awaits promotion. Native/mobile/actualkeyboard/
compiledclient/PDFpixels remain unverified after priorChromeEPERM.
No backend/original/raw/frozen/git/supervisorwrites;existingdirtyworkpreserved.
Fullqueue/humangates/21originalsremain;noGOAL_DONE.Report20261111T184609Z.md;
logsweb/.smoke/annotation-disputes-*. Next annotation document/role transitions
and task-detail refresh;native acceptance when allowed;no duplicateprocessing.

# Current checkpoint — annotation adjudication request/task ownership — 2026-11-11T18:39:46Z

Latest handoff assigns annotation review. Fixed editable pending adjudication,
repeated submit, remembered name following changed props, and cross-task draft
leak on identical document/field.6pre-fix RU/KKfailures;87focused/1327fullpassed+
2skipped74files;lint/types/finalisolatedbuild passed;generatedconfigsrestored.
4realBFF+DOMchecks passed (2GETnav+2writes); total intended fixtures4blindtasks/
8submissions/4decisions on existing synthetic doc. Mistaken aggregate --help
started setup: interrupted130;1extra synthetic project/PDF/rule job COMPLETED,
0tasks;no models/corpusprocessing.40GET-onlycorpuschecks firstpreview;14HTTPeach
ordinary/preview,finalrebuiltpreview14+8annotationrouteshellchecks passed.
Both owned3120sessionsstopped130;finalrefusalverified;3100/API8001readiness200.
Build.next-annotation-adjudication-pending awaits promotion;native/mobile/actual
keyboard/compiledclient/PDFpixels stillunverifiedafterpriorChromeEPERM.
No backend/model/realcorpus/original/git/supervisorwrites;existingchangeskept.
Fullqueue/humangates/21originalsremain;noGOAL_DONE. Report20261111T183946Z.md;
logsweb/.smoke/annotation-adjudication-*. Next adjudication transientrefresh/
document-role transitions/nativeacceptance;no duplicatecorpusprocessing.

# Current checkpoint — annotation task navigation — 2026-11-11T18:32:55Z

Latest handoff assigns annotation review. Fixed cached task navigation retaining
language filter/pending assignment/error state: DocumentsSection keyed by task id;
remembered annotator retained.4pre-fix failures;81focused passed;initialfocused
5s adjudication timeout cascaded25failures,rerun15s passed;full default timeout
1321passed+2skipped/74files;lint/types/isolatedbuild passed,generatedconfigs
restored/no diff.2GET-only realBFF RU/KK checks on existing synthetic tasks;
40GET-onlycorpus checks preview3120;14HTTP each3100/3120 passed. Owned3120
stoppedCtrl-C130/refusalverified;3100/API8001readiness200 preserved. Assisted
BoQ sample scope already filtered server-side;no speculative change. Build
.next-annotation-task-navigation awaits promotion;native/mobile/keyboard/PDFpixels
unverified after priorChromeEPERM. No backend/model/corpusprocessing/original/git/
supervisorwrites;existingdirtyworkpreserved. Fullqueue/humangates/21originals
remain;noGOAL_DONE. Report20261111T183255Z.md;logsweb/.smoke/annotation-task-navigation-*.
Next annotation document/role transitions/native acceptance;no repeat processing.

# Current checkpoint — annotation BoQ row deletion — 2026-11-11T18:26:30Z

Latest handoff assigns annotation review. Fixed removed unsaved BoQ row retaining
active evidence target: clear target/errors/notice, focus Add line; preserve other
row's selection.2 pre-fix failures;77 focused/1317 full passed+2 skipped,74 files;
lint/types/isolated .next-annotation-row-delete build passed, generated configs
restored/no diff.2 RU/KK real-BFF checks:1 synthetic BoQ upload/rule job +2 blind
draft tasks; reused key saves no inherited evidence. Initial jsdom multipart422
harness corrected with native Node setup.40 GET-only corpus checks preview3120
and14 HTTP each3100/3120 passed. Owned3120 stopped Ctrl-C130/refusal verified;
3100/API8001 readiness200 preserved. Build awaits promotion; native/mobile/actual
keyboard/PDF pixels unverified after prior Chrome EPERM. No backend/model/corpus/
original/git/supervisor writes; existing dirty work preserved. Full queue/human
gates/21originals remain;noGOAL_DONE. Report20261111T182630Z.md;logsweb/.smoke/
annotation-row-delete-*. Next task/document/role transitions + assisted BoQ sample
scope and native acceptance when available. Do not repeat corpus processing.

# Current checkpoint — annotation metrics task ownership — 2026-11-11T18:19:21Z

Latest Claude handoff still assigns annotation UI review. Fixed computed scores
following navigation to a new task and overriding newer stored GET results.
Task-keyed local state; score POST updates scoped list cache, GET authoritative.
4pre-fix failures;73focused/1313fullpassed+2skip74files;lint/types/isolated
.next-annotation-metrics build passed,generated configs restored/no diff.
2RU/KKrealBFFmetrics checks pass;initial harness expectation nothing_scored
corrected to incomplete gold/n=0.3harness runs appended12empty synthetic tasks/
10score rows,no labels or quality claim.40GET-onlycorpuschecks+14HTTP each3100/
3120pass. Owned3120stoppedCtrl-C130/connectionrefused;3100/API8001preserved.
Build awaits promotion;native/mobile/keyboard/compiledclient/PDFpixels unverified
following prior browser refusal. No backend/model/corpusprocessing/original/git/
supervisorwrites;existingdirtyworkpreserved. Fullqueue/humangates/21originals
remain;noGOAL_DONE. Report20261111T181921Z.md;logsweb/.smoke/annotation-metrics-*.
Next annotation BoQ/task navigation and native acceptance when available.

# Current checkpoint — annotation form refresh recovery — 2026-11-11T18:13:32Z

Latest Claude handoff still assigns annotation review. Transient form GET errors
now retain editor/draft/comment/evidence/focus and confirmed submit lock; RU/KK
notice + retry, writes fenced until successful GET. Initial error retry added;
401/403/404 hide cache through503 until same-query success. Refreshed submitted
state locks editor. Four pre-fix failures;65 focused/1305 full passed+2 skipped,
74files;lint/types/isolated .next-annotation-refresh build passed. Generated
configs restored/no diff. Two real BFF workspace RU/KK checks passed with two
fresh synthetic tasks/drafts, client-injected503 and real GET recovery; PDF paint
simulated.40GET-only corpus checks preview3120 +14HTTP each3100/3120passed.
Owned3120stoppedCtrl-C130/connectionrefused;3100/API8001return200. Build awaits
promotion; native/mobile/keyboard/compiledclient/PDFpixels unverified after prior
browser refusal. No backend/model/corpus/original/git/supervisorwrites; existing
changes preserved. Fullqueue/humangates/21originalsremain;noGOAL_DONE.
Report20261111T181332Z.md;logs web/.smoke/annotation-refresh-*. Next annotation
BoQ/metrics/task transitions + native acceptance when available.

# Current checkpoint — annotation workspace evidence/save ownership — 2026-11-11T18:08:26Z

Latest Claude handoff still requests annotation UI review. Fixed cross-page
attachment retaining old bbox/text; PDF pick now owns its page and clears old span;
pending draft/final save locks field/comment/evidence/assisted-line edits, fences
PDF picks/repeated submit. 8 pre-fix failures;74 focused passed;1297 full passed,
2 skipped/74files;lint/types/isolated .next-annotation-workspace build passed.
Generated configs restored/no diff. New real BFF+DOM workspace smoke2RU/KKpassed,
2fresh blind tasks/drafts on existing synthetic doc; initial harness expected-shape
failure(text:null) corrected.40GET-only corpus checks preview3120+14HTTPeach3100/
3120passed. Owned3120stoppedCtrl-C130/connectionrefused;3100/API8001preserved.
Build awaits promotion. Native/mobile/keyboard/compiled-client/PDFpixels remain
unverified after prior browser refusal. No backend/model/corpus/original/git/
supervisor writes; other writers' changes preserved. Fullqueue/humangates/
21originalsremain;noGOAL_DONE. Report20261111T180826Z.md; logs web/.smoke/
annotation-workspace-*. Next annotation transient form-refresh/error recovery,
then native/mobile acceptance when available. Prior adjudication fix retained.

# Current checkpoint — annotation adjudication evidence — 2026-11-11T18:01:40Z

Latest handoff now requests annotation UI REVIEW after committed4379a29; read
ANNOTATION_SPEC and reviewed current wire/UI/tests. Fixed DisputeCard adopting
A evidence when choosing B/manual answer; source follows chosen label, clears on
manual value/flag change, chosen page shown.10pre-fixfailures;66focusedpassed.
Initialfull1288pass/1BoQtimeout/2skip;final1289passed/2skip74files;lint/types/build
passed,generatedconfigsrestored.2realBFF+DOMRU/KKadjudicationspassed;synthetic
setup1project/1rule-onlyPDF/2blindtasks/4real422/4submissions;noaccuracyclaim.
40GET-onlycorpusDOM+14HTTPeach3100/3120passed. Preview3120stoppedCtrl-C130 and
connectionrefused;3100/API8001preserved;.next-annotation-reviewawaitspromotion.
Native/mobile/keyboard/PDFpixelsstillunverifiedafterpriorrefusal. No backend/
model/realcorpus/original/git/supervisorwrites;otherwriterbackendchangespreserved.
Fullqueue/humangates/21originalsremain;noGOAL_DONE. Report20261111T180140Z.md;
logsweb/.smoke/annotation-review-*;reusable npm run smoke:annotation documented.
Next annotation review: workspace cross-page source attachment/pending-save edits,
then native/mobile acceptance. Previous chat/PDF/corpus fixes need no repetition.

# Current checkpoint — chat refresh draft preservation — 2026-11-11T12:53:21Z

History/list refresh failures no longer unmount chat or lose composer/focus/active
request. RU/KK stale notice/retry;401/403/404 hide cache through503 until successful
same-query read.2pre-fixfailures;17finalfocused/1219fullpassed+2skip71files;
lint/types/isolated.next-chat-refresh build/restoredtypes pass.40GET-onlycorpus
checks preview3120+14HTTPeach3100/3120 pass. Chat faults synthetic;native/mobile/
compiledclient/pixels unverified after prior denial. Preview stoppedCtrl-C/130 after sandbox-deniedSIGTERM;
3100/API8001 preserved,buildawaitspromotion. Existingdirtyworkpreserved;no commit/
backend/model/corpus/reprocess/validation/original/supervisor writes. Fullqueue/
humangates/21originals/safeDTOhandoffs remain;noGOAL_DONE.
Report20261111T125321Z.md;logsweb/.smoke/chat-refresh-*.log.
Next real-document keyboard/raw-code sweep; do not redo completed processing.

# Current checkpoint — page-only PDF source focus — 2026-11-11T12:49:18Z

Page-only citations now scroll/focus the labelled canvas after successful paint;
no highlight invented. Manual zoom/page/refresh focus and reduced motion retained.
4pre-fix failures;8new regressions;1209fullpassed+2skipped71files;lint/types/
isolated.next-pdf-page-source build/restoredtypes passed. Source/tests independently
integrated in521c357 during resume; Codex made no commit. GET-only corpus harness
extended RU/KK;final40passed ordinary3100;final lint/types/diffcheck passed.
Initial corpus attempt blocked by503 DB unavailable; containers then stopped.
On Nov11 infrastructure independently restored;readiness/findings200. Prior HTTP
14checks each3100/3120passed. Preview3120 now absent;main3100PID55955/API55334
preserved. Native/mobile/actualscroll/PDFpixels/runtimebundleidentity unverified.
No backend/model/corpus/reprocess/validation/original/git/supervisor writes;
fullqueue/humangates/21originals and safeDTOhandoffs remain. NoGOAL_DONE.
Report20261111T124918Z.md;logsweb/.smoke/pdf-page-source-*.log. Next raw-code/keyboard
sweep/nativeacceptance; do not redo this integrated source fix or corpus processing.

# Current checkpoint — PDF source reduced motion — 2026-11-07T10:27:55Z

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

# Current checkpoint — localized BoQ schema fallback — 2026-11-07T10:24:08Z

Required docs/latest CLAUDE_TO_CODEX (~02:00) read. Claude owns backend;
no corpus reprocess/validation/comparison. Unknown table schema now uses RU/KK
safe label instead of raw backend enum; known metadata/value/source paths intact.
- 6 pre-fix failures;43focused/1199fullpassed+2skipped71files;lint/types/isolated
  build/restoredtypes/final lint/diffcheck passed. Fixture-only initial live2fail
  fixed by retaining unrelated original flags; no source-data/accuracy claim.
-40GET-onlycorpusDOM+14HTTP each3100/new3120 passed; new schema cases synthetic.
  Native/mobile/compiledclient/PDFpixels remain unverified after prior denial.
- Owned3120stoppedCtrl-C/130/no listener;3100PID56634retained. Newbuild
  .next-schema-fallback awaits promotion. Pre-existing dirty work preserved.
- Next latest-handoff raw-code/keyboard sweep; fieldreason/stagenote/package
  fingerprint API handoffs/fullqueue/human/productiongates+21originals remain.
  No backend/model/corpus/original/git/supervisorwrites;noGOAL_DONE.
  Report20261107T102408Z.md;logsweb/.smoke/schema-fallback-*.

# Current checkpoint — package cached report refusal — 2026-11-07T10:20:05Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) and required
project docs read. Claude owns backend; no corpus reprocess/validation/comparison.
- Package RunPanel GET 401/403/404 hides cached report/evidence/decision forms;
  503 retry and unrelated success cannot restore it. Successful report data
  restores rendering. Ordinary network-error draft retention still passes.
- 6 valid pre-fix failures; 24 focused passed / 1 skipped; 1193 full passed /
  2 skipped, 71 files; lint/types/isolated build/restored types/diff check passed.
- 38 GET-only actual-corpus DOM + 14 HTTP checks each 3100/new 3120 passed;
  /packages 200 each. Package faults synthetic; native/mobile/PDF pixels still
  unverified after prior explicit denial. No accuracy/ACL/cache-erasure claim.
- Owned 3120 stopped Ctrl-C/130, no listener; 3100 PID 56634 retained. Build
  .next-package-access awaits promotion. Pre-existing dirty work preserved.
- Next latest-handoff raw-code/keyboard sweep; safe reason/note/package-fingerprint
  API handoffs/full queue/human/production gates + 21 originals remain. No backend/
  model/corpus/original/git/supervisor writes. Report 20261107T102005Z.md;
  logs web/.smoke/package-access-*; no GOAL_DONE.

# Current checkpoint — correction cached access refusal — 2026-11-07T10:16:38Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) and required
project docs read. Claude owns backend; no corpus reprocess/validation/comparison.
- Correction documents/fields401/403/404 hide cached field value/label until
  successful same-query read;503 retry does not restore. Network-only draft and
  focus retention remains. Mounted visibility only, not backend ACL/cache erasure.
-12validpre-fixfailures;84focused/1187fullpassed+2skipped71files;lint/types/
  isolatedbuild/restoredtypes/diffcheck passed. Initial fixture error recorded.
-38GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed; refusals/checkpoint
  synthetic; native/mobile/PDFpixels remain unverified after prior explicit denial.
- Owned3120stoppedCtrl-C/130/no listener;3100PID56634retained;build
 .next-correction-access awaits promotion. Existing dirty work preserved.
- Next package RunPanel cached-access regression (still displays data on definitive
  refusal); safe reason/note/packagefingerprint handoffs/fullqueue/human/production
  gates+21originals remain. No backend/model/corpus/original/git/supervisorwrites.
  Report20261107T101638Z.md;logsweb/.smoke/correction-access-*;noGOAL_DONE.

# Current checkpoint — analyzer/validation refused retry — 2026-11-07T10:12:31Z

Canonical checkpoint/ALL_TASKS_PLAN/CLAUDE_TO_CODEX (~02:00) and required docs read.
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Refusal401/403/404 survives retry503 for analyzer endpoints/deep links and
  validation project/linked/later pages. Shared query-scoped latch clears only
  on successful data update; unrelated success cannot clear it. Existing local
  job404/finding404 and standalone5xx draft/focus semantics retained.
-26pre-fix failures;111focused/1175fullpassed+2skipped71files;lint/types/build/
  restoredtypes/diffcheck passed. Initial build test-type failure preserved/fixed.
-36GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed; refusals synthetic.
  Native/mobile/PDFpixels remain unverified after prior explicit denial;no bypass.
- Owned3120stoppedCtrl-C/130;3100retained;.next-access-retry awaits promotion.
  Pre-existingdirtywork kept;no backend/model/corpus/original/git/supervisorwrites.
- Next correction/package cached-access sweep; safe reason/note/packagefingerprint
  handoffs/fullqueue/human/productiongates+21originals remain. NoGOAL_DONE.
  Report20261107T101231Z.md;logsweb/.smoke/access-retry-*.

# Current checkpoint — review-session cached access refusal — 2026-11-07T10:06:29Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) read.
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Session GET401/403/404 hides cached finding/history/report/recovery controls;
  refusal stays latched through later503 until successful GET. Localized retry,
  starting polling stops; transient-only draft/focus retention unchanged.
-12original pre-fix failures +6refusal→503 failures;72focused/1169fullpassed+
  2skipped71files;lint/types/isolatedbuild/restoredtypes/diffcheck passed.
-36GET-only corpus DOM+14HTTP each3100/new3120 passed; session denials synthetic.
 Native/mobile/PDFpixels remain unverified after prior explicit denial;no bypass.
- Owned3120 stoppedCtrl-C/130;3100 retained;.next-session-access awaits promotion.
 Existingdirtywork preserved;no backend/model/corpus/original/git/supervisor writes.
- Next: test analyzer/validation refusal→503 retry (latest-error-only handling),
  then correction/package cached-access sweep. Existing safe reason/note/package
 fingerprint handoffs/fullqueue/human/production gates+21originals remain.
 Report20261107T100629Z.md;noGOAL_DONE.

# Current checkpoint — validation cached access refusal — 2026-11-07T10:01:51Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) read.
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Project/later-page401/403/404 hide cached findings/run/counts/filter facets;
  linked-finding401/403 hide snapshot; linked404 stays missing-finding semantics.
  Successful GET alone restores. Project read refusal disables validation start.
  Network/5xx draft/filter/focus preservation remains covered.
-11pre-fixfailures;initial6focus regressions fixed by stable filter ownership;
 80focused/1157fullpassed+2skipped71files;lint/types/isolatedbuild/restoredtypespass.
-36GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed; denials synthetic.
 Native/mobile/PDFpixels unverified after prior explicit denial;no retry/bypass.
- Owned3120stoppedCtrl-C/130/no listener;3100PID56634retained;build
 .next-validation-accessawaitspromotion. Pre-existing dirty work preserved.
 No backend/model/corpus/original/raw/frozen/git/supervisorwrites.
 Fullqueue/human/productiongates+21originalsremain;noGOAL_DONE.
 Report20261107T100151Z.md;safe reason/note/packagefingerprint handoffs remain.

# Current checkpoint — analyzer cached access refusal — 2026-11-07T09:56:40Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) read.
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Fields/BoQ/pages/jobs401/403/404 hide cached analyzer/PDF; failing endpoint
  retry restores only on successful GET. Job401/403 blocks;job404 stays local.
  Transient network/5xx draft retention remains covered.
-12pre-fixfailures;1146fullpassed+2skipped71files;lint/types/isolatedbuild/
 restoredconfigs/diffcheck pass. Initial job retry-count fixture failures recorded.
-34GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed;denials synthetic.
 Native/mobile/PDFpixels unverified after prior denial;no retry/bypass.
- Owned3120closedCtrl-C/130/no listener;3100PID56634retained;build
 .next-analyzer-accessawaitspromotion. Pre-existing dirty work preserved.
 No backend/model/corpus/original/raw/frozen/git/supervisorwrites.
 Fullqueue/human/productiongates+21originalsremain;noGOAL_DONE.
 Report20261107T095640Z.md;safe reason/note/packagefingerprint handoffs remain.

# Current checkpoint — analyzer metadata outage — 2026-11-07T09:51:01Z

Canonical checkpoint/ALL_TASKS_PLAN/CLAUDE_TO_CODEX (~02:00) read. Real corpus
already collected; no repeat reprocess/validation/comparison; backend untouched.
- Network/5xx document-metadata GET retains cached analyzer/BoQ page/correction
  draft and deep-link project identity; RU/KK notice/retry focus.401/403/404 block
  cached access; independent field read/sequence fences unchanged.
-3pre-fix failures;39focused/1129fullpass+2skip70files;final13navigationpass after
  adding2authcases;lint/types/isolated.next-document-refreshbuild/restoredconfigs
  pass. Logs web/.smoke/document-refresh-*.log;report20261107T095101Z.md.
-32GET-onlyactualcorpusDOM+14HTTP each3100/new3120pass. Failure synthetic;
  native/mobile/PDFpixels unverified after prior explicit denial, no bypass.
- Owned3120closedCtrl-C/130/no listener;3100PID56634retained;promotion pending.
  Pre-existing dirty work preserved. No backend/model/corpus/original/raw/frozen/
  git/supervisorwrites. Fullqueue/humangates+21originalsremain;noGOAL_DONE.

# Current checkpoint — paged validation refresh — 2026-11-07T09:46:34Z

Read canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00).
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Failed later/filtered findings-page GET retains cached cards/open comment/focus;
  existing RU/KK stale notice and region retry focus; finding/version fences intact.
-4pre-fix failures;82focused before2extra cases;1126fullpassed+2skipped70files;
 lint/types/isolated.next-validation-page-refresh build/restoredconfigs passed.
 Initial harness type mismatch fixed;generatedconfigs have no diff.
-30GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed;GETfailure synthetic.
 Native/mobile/keyboard/PDFpixels UNVERIFIED after prior explicit browser denial.
- Owned3120stoppedCtrl-C/130;3100PID56634retained;newbuildawaitspromotion.
 No backend/model/corpus/original/raw/frozen/git/supervisorwrites;dirtyworkpreserved.
 Fullqueue/human/research/productiongates+21originalsremain;noGOAL_DONE.
 Report20261107T094634Z.md;existing safe reason/note/packagefingerprint handoffs remain.

# Current checkpoint — validation list refresh — 2026-11-07T09:42:03Z

Read canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00).
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Failed findings-list GET retains cached results/filters/open review drafts;
  RU/KK stale notice and retry focus. Same-run refresh preserves state, new run
  resets filters. Separate finding GET/version fences remain in force.
-2pre-fix failures;48focused before2extra cases;1120fullpassed+2skipped70files;
 lint/types/isolated.next-validation-snapshot build/restoredconfigtypes pass.
-28GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed;GETfailure synthetic.
 Native/mobile/keyboard/PDFpixels UNVERIFIED after prior explicit browser denial.
- Owned3120stoppedCtrl-C/130/no listener;3100PID56634retained;promotion pending.
 No backend/model/corpus/original/raw/frozen/git/supervisorwrites;dirtywork kept.
 Fullqueue/human/research/productiongates+21originalsremain;noGOAL_DONE.
 Report20261107T094203Z.md;safe reason/note/packagefingerprint handoffs remain.

# Current checkpoint — preserve BoQ refresh state — 2026-11-07T09:37:13Z

Read canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00).
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Failed BoQ GET retains cached rows/page/focus; RU/KK stale notice and retry
  focus. No false empty extraction on failed reads; new extraction resets page.
-2pre-fix failures;53focused/1116fullpassed+2skipped70files;lint/types/isolated
 .next-boq-refresh build/restoredconfigtypes/final lint/diffcheck passed.
 Initialfull1114pass/2fail: SSR error fixture retried on render; fixture fixed.
-26GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed. GETfailure synthetic;
 native/mobile/keyboard/PDFpixels UNVERIFIED after prior explicit denial.
- Owned3120stoppedCtrl-C/130/closed;3100PID56634retained;buildawaitspromotion.
 No backend/model/corpus/original/raw/frozen/git/supervisorwrites;dirtyworkpreserved.
 Fullqueue/human/research/productiongates+21originalsremain;noGOAL_DONE.
 Report20261107T093713Z.md;safe reason/note/packagefingerprint handoffs remain.

# Current checkpoint — localized session failure — 2026-11-07T09:32:25Z

Read canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00).
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Failed session now explains start failure in RU/KK instead of rendering arbitrary
  backend exception text; recovery hint still depends on resumable; snapshot intact.
-12pre-fix failures;60focused/1112fullpassed+2skipped69files;lint/types/isolated
 .next-session-error build/restoredconfigtypes/final lint/diffcheck passed.
-24GET-onlyactualcorpusDOM+14HTTP each3100/new3120passed. Failure fixtures synthetic;
 native/mobile/keyboard/PDFpixels UNVERIFIED after prior explicit denial.
- Owned3120stoppedCtrl-C/130/closed;3100PID56634retained;buildawaitspromotion.
 No backend/model/corpus/original/raw/frozen/git/supervisorwrites;dirtyworkpreserved.
 Fullqueue/human/research/productiongates+21originalsremain;noGOAL_DONE.
 Report20261107T093225Z.md;existing safe reason/note/packagefingerprint handoffs remain.

# Current checkpoint — cached review-session read failure — 2026-11-07T09:29:00Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) read.
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Failed session GET retains cached decision form/comment/focus; RU/KK notice,
  write/recovery fences until successful read, stable retry focus. Four new
  pre-fix failures plus strengthened reconciliation failure;50focusedpassed.
-1102fullpassed/2skipped69files;lint/types/isolated.next-session-readback build,
  restoredconfigtypes/final lint/diffcheckpassed;generatedconfigsunchanged.
-24GET-onlycorpusDOM+14HTTP eachordinary3100/new3120passed. New session failure
  tests synthetic; compiled browser/native/mobile/PDFpixels UNVERIFIED after
  prior explicit denial. Build awaits promotion;owned3120closedCtrl-C/130.
- No backend/model/corpus/original/frozen/git/supervisor writes;existingdirtywork
  preserved. Fullqueue/human/research/productiongates+21originalsremain.
  Report20261107T092900Z.md;noGOAL_DONE.

# Current checkpoint — review-session correction refresh — 2026-11-07T09:25:30Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) read.
Claude owns backend; no duplicate corpus processing/validation/comparison.
- Cached review correction inputs persist after failed GET, with RU/KK notice,
  retry focus and existing error/fetch/sequence fences.2 pre-fix RU/KK failures.
-1098fullpassed/2skipped69files;lint/types/isolated.next-review-correction
 build/restoredtypes/final lint pass;generatedconfigsunchanged.
-24GET-onlycorpusDOM+14HTTPeach3100/new3120pass. Synthetic checkpoint/GETfault;
 selected actual fields. Native/mobile/browser/PDFpixels UNVERIFIED afterprior
 denial. Newbuildawaitspromotion;owned3120closedCtrl-C/130;3100PID56634retained.
- No backend/model/corpus/original/frozen/git/supervisor writes;existingdirtywork
 preserved. Fullqueue/human/research/productiongates+21originalsremain.
 Report20261107T092530Z.md;noGOAL_DONE.

# Current checkpoint — analyzer failed field refresh — 2026-11-07T09:20:49Z

Canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00) read.
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Cached analyzer cards/dialog/draft/focus survive failed fields GET; RU/KK warning,
  all decisions fenced while fetching/error, modal GET retry retains form focus.
-4pre-fixfailures/74focused/1096fullpassed+2skipped68files;lint/types/isolated
 .next-analyzer-readback build/restoredtypes/diffcheckpassed;configsunchanged.
-22GET-onlyactualcorpusDOM+14HTTP eachordinary3100/new3120passed. Failure injected;
 native/mobile/browser/PDFpixelsUNVERIFIED afterprior denial;promotionpending.
- Owned3120stoppedCtrl-C/130;3100retained. No backend/model/corpus/original/git/
 supervisorwrites;existingdirtyworkpreserved. Fullqueue/human/research/production
 gates+21originalsremain. Report20261107T092049Z.md;noGOAL_DONE.

# Current checkpoint — finding failed readback — 2026-11-07T09:16:25Z

Read canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00).
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Finding detail read failure preserves mounted draft/focus and cached snapshot;
  localized retry notice, send/reset fence until successful GET. Retry focuses
  retained form; newer versions keep explicit-new-decision requirement.
- 2 pre-fix failures;29 focused/1092 full passed+2 skipped68files;lint/types/
  isolated .next-finding-readback build/restored-configtypes/final lint passed.
- 20 GET-only actual-corpus DOM checks +14 HTTP each3100/new3120 passed.
  Failed GET/PATCH synthetic; native/mobile/keyboard/PDF pixels UNVERIFIED after
  prior browser denial. New bundle awaits orchestrator promotion.
- Owned3120 stoppedCtrl-C/130;3100PID56634 retained. No backend/model/corpus/
  original/git/supervisorwrites;existingdirtywork preserved. Fullqueue/human/
  research/productiongates+21originals remain. Report20261107T091625Z.md;noGOAL_DONE.

# Current checkpoint — finding decision drafts — 2026-11-07T09:11:24Z

Read canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00).
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Finding drafts now pin the displayed version. Changed GET/conflict/lost-response
  data preserves comment but blocks send until explicit new decision clears draft.
  RU/KK warning, same-version/locale preservation, stable form focus on reset.
-2 pre-fix failures;1088 full passed/2 skipped68files;lint/types/isolated
 .next-finding-draft build/restored-configtypes/final lint/diffcheck passed.
-20GET-onlyactualcorpusDOMchecks+14HTTP eachordinary3100/new3120passed.
 Initiallive18pass/2fail was notification timing; corrected DOM wait. Synthetic
 concurrency tests separate; native/mobile/keyboard/PDFpixels remain UNVERIFIED.
- Owned3120stoppedCtrl-C/130/closed;3100PID56634retained. Newbuildawaitspromotion.
 No backend/model/corpus/original/git/supervisorwrites;dirtyworkpreserved.
- Safe reason/note/filter/packagefingerprint handoffs unchanged; fullqueue/human/
 research/productiongates+21originalsremain. Report20261107T091124Z.md;noGOAL_DONE.

# Current checkpoint — remaining numeric labels — 2026-11-07T09:05:14Z

Read canonical checkpoint/ALL_TASKS_PLAN/latest CLAUDE_TO_CODEX (~02:00).
Claude owns backend; no corpus reprocess/validation/duplicate comparison.
- Shared NBSP formatter now covers three review-progress counters and BoQ row
  heading/source accessible labels in RU/KK; indices/item codes unchanged.
-4pre-fix failures;49focused/1084fullpassed+2skipped68files;lint/types/isolated
 .next-numeric-labels build/restoredconfigtypes/final lint/diffcheckpassed.
-18GET-onlyrealcorpusDOMchecks+14HTTP eachordinary3100/new3120passed. Initial
 live16pass/2fail:sample now784rows; dedicatedactual2146-rowdocument fixes stale
 harness assumption. DOM/PDFsimulation;native/mobile/keyboard/pixelsUNVERIFIED.
- Owned3120stoppedCtrl-C/130/closed (SIGTERM denied);3100PID56634retained.
 Newbuildawaitspromotion. No backend/models/corpus/git/supervisorwrites.
- Safe reason/note/filter/packagefingerprint handoffs unchanged;fullqueue/human/
 research/productiongates+21originalsremain. Report20261107T090514Z.md;noGOAL_DONE.

# Current checkpoint — finding/analyzer row identity — 2026-11-07T09:00:26Z

Read canonical checkpoint/ALL_TASKS_PLAN/CLAUDE_TO_CODEX latest~02:00. Backend
Claude-owned; no corpus reprocess/validation/duplicate comparison.
- Fixed finding affected_lines display: zero-based API indices now rendered +1,
  consistent with analyzer, using NBSP formatter. Two pre-fix RU/KK failures.
-61focused/1080fullpassed+2skipped68files;lint/types/isolated.next-finding-row
 build/restoredconfigtypes/diffcheckpassed. Initialfull1oldexpectationfailure.
-16GET-onlyactualcorpusDOMchecks+14HTTP eachordinary3100/new3120passed. Real linked
 finding/BoQ row identity verified; jsdom/PDFsimulation, no native/accuracyclaim.
- Owned3120 stopped/130/closed;ordinary3100PID56634retained. Newbuildawaitspromotion.
 No backend/models/corpus/git/supervisorwrites;preexistingdirtyworkpreserved.
- Safe fieldreason/stagenote/affectedfieldfilter/packagefingerprint handoffs remain.
 Backend future explanation row display also zero-based;proposal in report, no
 historical rewrite. Fullqueue/human/research/productiongates+21originalsremain.
 Report20261107T090026Z.md;noGOAL_DONE.

# Current checkpoint — correction dialog keyboard return — 2026-11-07T08:56:18Z

Read canonical checkpoint/ALL_TASKS_PLAN and latest CLAUDE_TO_CODEX (~02:00).
Backend remains Claude-owned; no corpus reprocess/validation/duplicate comparison.
- Field correction dialog now restores Edit focus, or field article during pending
  decision; completion does not steal focus.6 pre-fix failures;50 focused passed.
-1078fullpassed/2skipped68files;lint/types/isolated.next-field-dialog build and
 restored configs/final lint/types/diffcheck passed. Logs web/.smoke/field-dialog-*.
-14GET-only actualcorpusDOMchecks+14HTTP ordinary3100passed. Includes actual-field
 cancel focus; synthetic mutation tests separate. No live review/data writes.
- Current tool: iab unavailable,no browser inventory; nativeChrome explicitly
 rejected “Computer Use was not approved to use Google Chrome”. No bypass.
 Native/mobile/keyboard/PDFpixels remain UNVERIFIED. No ownedserver;3100PID56634
 retained;3120closed. New build awaits promotion;no git/supervisor/model writes.
- Report20261107T085618Z.md. Existing dirtywork preserved. Backendreason/note/filter
 handoffs,expandedqueue,human/research/production gates+21missingoriginals remain.
 NoGOAL_DONE.

# Current checkpoint — history retry keyboard focus — 2026-11-07T08:53:04Z

Read CODEX_GOAL/CLAUDE_TO_CODEX; latest handoff2026-11-07~02:00. Claude owns backend.
No corpus reprocess/validation. Report20261107T085304Z.md.
- Failed older-history retry now retains keyboard position when final page removes
  retry control; moved focus preserved.2pre-fixRU/KKfailures;24focusedpassed.
- First fullrun1050pass/22fail/2skip with extreme wall-time pauses, not green.
  Final bounded fullrun1072passed/2skipped68files19.22s;lint/types/isolated
  .next-history-retry build/restored-configtypes/diffcheck passed.
- Ordinary3100:12GET-only corpus component checks+14HTTP passed. Retry fault
  injection synthetic; nativebrowser/mobile/PDFpixels remain UNVERIFIED.
- Orchestrator independently integrated changes in87e10a8;Codex no commit/restart.
  Existing3100PID56634 retained; no owned server started;3120closed.
- Safe APIreason/stagenote/affectedfieldfilter/packagefingerprint handoffs unchanged.
  Fullqueue/human/research/productiongates+21missingoriginals remain;noGOAL_DONE.

# Current checkpoint — validation delayed-page focus — 2026-11-06T21:25:07Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07~02:00. Claude owns backend.
No corpus reprocess/validation/duplicate comparison. Report20261106T212507Z.md.
- Delayed finding-page success/error no longer steals focus moved to filters.
 4 pre-fix RU/KK failures;28final focused passed. Full suite1066passed/2skipped
 before2extra tests; production code unchanged afterwards. Lint/types/isolated
 .next-validation-focus build/restored-configtypes/diffcheck passed.
-12GET-onlyactualcorpusDOMchecks eachordinary3100/new3120;14HTTPeachpassed.
 Delay explicitly injected; nativebrowser/mobile/keyboard/PDFpixels UNVERIFIED
 afterprior denial. No accuracy claim. Owned3120stopped/130/closed;3100PID48836
 retained. Buildawaitspromotion;preexistingdirtywork preserved.
- Safe APIreason/stagenote/affectedfieldfilter and package dependencyfingerprint
 handoffs unchanged. No backend/models/corpus/original/git/supervisorwrites.
 Fullqueue/human/research/productiongates and21historicaloriginals remain;noGOAL_DONE.

# Current checkpoint — analyzer history keyboard focus — 2026-11-06T21:21:43Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07~02:00. Claude owns backend.
No corpus reprocess/validation/duplicate comparison. Report20261106T212143Z.md.
- Final older-history page removed focused control; now focuses labelled history
  only for its owning request, preserving focus moved elsewhere.2pre-fixRU/KK
  failures;20focused/1062fullpassed+2skipped68files;lint/types/isolated
  .next-history-focus build/restored-configtypes/diffcheckpassed.
-12GET-onlyrealcorpusDOMchecks eachordinary3100/new3120;14HTTPeachpassed.
  History focus itself synthetic;nativebrowser/mobile/keyboard/PDFpixels remain
  UNVERIFIED after prior denial. No accuracy claim.
- Owned3120stoppedCtrl-C/130/closed;3100PID48836retained;buildawaitspromotion.
  Preexistingdirtyworkpreserved;generatedconfigsrestored/nodiff.
- Safe APIreason/stagenote/affectedfieldfilter and package dependencyfingerprint
  handoffs unchanged. No backend/models/corpus/original/git/supervisorwrites.
  Fullqueue/human/research/productiongates and21historicaloriginals remain;noGOAL_DONE.

# Current checkpoint — validation reset keyboard focus — 2026-11-06T21:18:18Z

Read CLAUDE_TO_CODEX each iteration; latest2026-11-07~02:00. Claude owns backend.
No corpus reprocess/validation/duplicate comparison. Report20261106T211818Z.md.
- Reset filter button removal lost keyboard focus; now returns to first filter.
 2pre-fixRU/KKfailures;22focused/1059fullpassed+2skipped68files;lint/types/
 isolated.next-validation-resetbuild/restoredconfigtypes/diffcheckpass.
-12GET-onlyrealcorpusDOMchecks eachordinary3100/new3120;14HTTPeachpass.
 Nativebrowser/mobile/keyboard/PDFpixelsUNVERIFIED afterprior denial;no retry.
- Owned3120stoppedCtrl-C/130/closed;3100PID48836retained;buildawaitspromotion.
 Generatedconfigsrestored/no diff;preexistingdirtyworkpreserved.
- Backendfieldreason/stagenote/affectedfieldfilter handoff unchanged. No backend/models/
 corpus/reprocess/validate/upload/original/git/supervisorwrites. Fullqueue/human/
 research/productiongates and21historicaloriginalsremain;noGOAL_DONE.

# Current checkpoint — OCR table flag localization — 2026-11-06T21:15:40Z

Read CLAUDE_TO_CODEX every iteration; latest 2026-11-07 ~02:00. Claude owns backend.
No corpus reprocess/validation/duplicate comparison. Report 20261106T211540Z.md.
- RU/KK source:ocr + ocr_low_confidence localized; scan provenance and numeric-cell
  verification warning, no probability claim. Four pre-fix failures;35 focused pass.
-1057 full passed/2 skipped68files;lint/types/isolated .next-ocr-flags build and
  restored-config types pass;git diff check pass. Generated configs restored.
-12 GET-only actual-corpus UI checks each ordinary3100/new3120;14 HTTP each.
  OCR flags synthetic component evidence; PDF paint simulated, native browser/mobile/
  keyboard/PDF pixels UNVERIFIED after prior environment denial. No browser retry.
- Owned3120 stopped Ctrl-C/130;3100 PID48836 retained. Build awaits promotion.
- Source recheck:FieldOut still lacks persisted not_found reason;JobStageOut lacks
  success note_code. Existing backend dependency/finding-filter handoff unchanged.
- No backend/model/download/hosted/corpus/reprocess/validation/upload/git/supervisor
  writes; pre-existing dirty work preserved. Full queue/human/research/production
  gates and21 unmatched historical originals remain;no GOAL_DONE.

# Current checkpoint — package failed reconciliation — 2026-11-06T21:11:36Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07 01:10. Claude owns backend.
No reprocess/validation/duplicate comparison. Report20261106T211136Z.md.
- Failed package decision + failed GET no longer unmounts report/deletes drafts.
  RU/KK uncertainty notice; sends blocked until successful readback; committed
  sequence changes retain context fence. No POST replay.2pre-fix failures;
  4final RU/KK committed/uncommitted fault-injection regressions.
-1053fullpassed/2skipped68files;lint/types/isolated.next-package-readbackbuild/
  restoredconfigtypespass;gitdiffcheckpass.12GET-onlyrealcorpusregressions and
 14HTTPnew3120/14ordinary3100pass. Package acceptance synthetic, no live mutation.
- Owned3120stoppedCtrl-C/130/closed;3100PID48836retained. Newbuildawaitspromotion.
  Nativebrowser/mobile/keyboard/PDFpixelsunverified afterpriorenvironmentdenial.
- Concurrent orchestrator updates preserved; no backend/models/downloads/hosted/
  corpus/reprocess/validate/upload/git/supervisorwrites. Pending backenddependency
  fingerprint/fieldreason/stagenote/affectedfieldfilter unchanged. Fullqueue/human/
  research/productiongates and21missingoriginals remain;noGOAL_DONE.

# Current checkpoint — package review drafts — 2026-11-06T21:08:40Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07 01:10. Claude owns backend.
No reprocess/validation/duplicate comparison. Report20261106T210840Z.md.
- Package drafts survive concurrent row updates; stale seq or requirement count/status
  blocks sending until explicit clear/new-decision. Refusal retains text; successful
  receipt clears only saved row.4pre-fixconcurrencyfailures;14focusedpass/1skip.
-1049fullpass/2skip68files;lint/types/isolated.next-package-draftbuild/restoredtypespass.
-12GET-onlycorpusUIregressions+14HTTPnew/14ordinary3100pass. Package behavior synthetic;
  no live package mutation/accuracy claim. Nativebrowser/mobile/keyboard/pixelsunverified.
- Owned3120stoppedCtrl-C/130/portclosed;3100PID39909retained;buildawaitspromotion.
- NEW backendhandoff: requirement facts change through document decisions without target
  seq increment; need report revision/dependency fingerprint checked under existing lock.
  UI fences receivedupdatesonly. Existingreason/note/affectedfieldfilterpending.
- No backend/models/downloads/hosted/corpus/reprocess/validate/upload/git/supervisorwrites.
  Fullqueue/human/research/productiongates and21missingoriginalsremain;noGOAL_DONE.

# Current checkpoint — preserve field-review history — 2026-11-06T21:01:58Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07 01:10. Claude owns backend.
No reprocess/validation/duplicate comparison. Report20261106T210158Z.md.
- Embedded history now merged with fetched pages by ID under displayed review_seq;
  concurrent newer pages no longer erase known decisions.2pre-fixRU/KKfailures;
  17focusedpassed. Synthetic concurrency diagnostic, no corpus-failure/accuracyclaim.
- Initialfullrun concurrentwithbuild:10timeouts/1033passed+2skipped; notpassing.
  Final bounded npm test -- --maxWorkers=2:1043passed+2skipped68files. Lint/types/
  isolated.next-history-mergebuild passed; generatedconfigs restored/no diff;
  restoredconfigtypespassed. No timeoutdefaults changed.
-12GET-onlyrealcorpusUIregressionchecks new3120;14HTTPnew+14ordinary3100passed.
  Nativebrowser/mobile/keyboard/PDFpixels remainUNVERIFIED after earlierdenial.
- Owned3120stoppedCtrl-C/130/portclosed;3100PID39909retained;buildawaitspromotion.
  No backend/models/downloads/hosted/corpus/reprocess/validate/upload/git/supervisorwrites.
- Pending safe fieldreason/stagenote/affectedfieldfilter APIhandoff unchanged;fullqueue/
  human/research/productiongates and21missingoriginals remain;noGOAL_DONE.

# Current checkpoint — uncertain field decisions — 2026-11-06T20:56:21Z

Read CLAUDE_TO_CODEX each iteration; latest2026-11-07 01:10. Backend owned by Claude.
No reprocess/validation/duplicate comparison. Report20261106T205621Z.md.
- Field decision network/5xx now reconciles fields and correction findings; RU/KK
  uncertainty notice, preserved draft/sequence guards, no POST replay. HTTP409 readback
  failures caught without replacing the original rejection or unhandled promise.
- Initial4 assertion failures+2 unhandled read errors; final1041passed+2skipped68files;
  lint/types/isolated .next-field-decision build pass. Generated configs restored/no diff.
-12GET-only actual-corpusRU/KKchecks eachordinary3100/new3120; lost response explicitly
  injected, no review POST reaches API.14HTTPnew+14ordinarypassed. Initial ordinary HTTP
  command accidentally used default3101, refused; explicit3100 corrected/pass.
- Owned3120stoppedCtrl-C/130/portclosed;3100PID39909 retained; build awaits promotion.
  Nativebrowser/mobile/keyboard/PDFpixels remain UNVERIFIED after prior explicit denial.
- No backend/models/hosted/original/raw/frozen/reprocess/validate/upload/git/supervisorwrites.
  Pending safe fieldreason/stagenote/affectedfieldfilter APIhandoff unchanged. Fullqueue/
  human/research/productiongates and21missingoriginals remain; noGOAL_DONE.

# Current checkpoint — unavailable PDF source pages — 2026-11-06T20:52:15Z

Read CLAUDE_TO_CODEX each iteration; latest2026-11-07 01:10. Backend owned by Claude.
No reprocess/validation/duplicate comparison. Report20261106T205215Z.md.
- Out-of-bounds source pages no longer silently leave page1 without explanation:
  RU/KK alert after actualPDFbounds; manual navigation and valid-source recovery work.
-9prefixtestfailures;63focused/1031fullpassed+2skipped68files;final lint/types/buildpass.
-10GET-onlyactualDTOchecks new3120, PDFpaint/bounds simulated and invalidlink synthetic;
  14HTTPnew/14ordinary3100pass. Harness initial2failures from unscopedalertselector fixed.
- Owned3120stoppedCtrl-C/130/portclosed;3100PID39909/8001PID18345retained. Isolated
  .next-pdf-source-bounds awaits promotion. Generatedconfigs verified/restored; no diff.
- Nativebrowser/mobile/keyboard/PDFpixelsUNVERIFIED after prior explicitdenial; no retry.
  No backend/models/hosted/original/raw/frozen/reprocess/validate/upload/git/supervisorwrites.
- Pending safe fieldreason/stagenote/affectedfieldfilter APIhandoff unchanged. Fullqueue/
  human/research/productiongates and21missingoriginals remain; noGOAL_DONE.

# Current checkpoint — direct PDF page navigation — 2026-11-06T20:48:05Z

Read CLAUDE_TO_CODEX each iteration; latest2026-11-07 01:10. Backend owned by Claude.
No public reprocess/validation/duplicate comparison. Report20261106T204805Z.md.
- Added RU/KK direct PDF page input, real page-count bounds, unloaded-state guard,
  preserved input focus/source reselection/arrow synchronization; toolbar wraps.
-8 pre-implementation failures;54focused/1022fullpassed+2skipped68files; final lint/
  types/isolated .next-pdf-jump buildpass. Generatedconfigsrestored/no diff.
-10GET-only actual-corpusUIchecks on new3120;14HTTPnew/14ordinary3100 passed. Actual
  DTOs with simulatedPDFpaint; native/mobile/keyboard/pixels UNVERIFIED after prior
  explicit browser denial, no retry. Newbehavior awaits orchestrator3100promotion.
- Owned3120 stoppedCtrl-C/130/portclosed;3100PID39909/8001PID18345retained. No backend/
  models/downloads/hosted/corpuswrites/gitmutation/supervisor. Preexistingworkpreserved.
- Pending safe fieldreason/stagenote/affectedfieldfilter API handoff unchanged. Full
  writtenqueue/human/research/productiongates and21missingoriginals remain; noGOAL_DONE.

# Current checkpoint — PDF source focus — 2026-11-06T20:44:08Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07 01:10. Claude owns backend.
No public reprocess/validation or duplicate comparison. Report20261106T204408Z.md.
- PDF zoom/resize/manual return no longer repeatedly scrolls/focuses source highlight;
  deliberate reselection/deferred paint/resource retry preserved.4 pre-fix failures;
  46 focused/1014 full passed+2 skipped68files; final lint/types/isolatedbuild pass.
-10 GET-only real-corpus RU/KK component checks each ordinary3100/new3120;14 HTTP each.
  Added actual source-wiring/focus tests with simulated PDF.js paint; native browser/mobile/
  keyboard/pixels acceptance UNVERIFIED after prior explicit denial; no retry/bypass.
- Owned3120 stoppedCtrl-C/130/portclosed;3100PID39909/8001PID18345 retained. Build
  .next-pdf-focus awaits orchestrator promotion; generated configs restored/no diff.
- Concurrent backend changes belong to Claude, untouched. Pending safe fieldreason/stage
  note/affected_field_id handoff unchanged. No models/hosted/corpus writes/git mutation/
  supervisor. Fullqueue/human/research/production gates and21missing originals remain.

# Current checkpoint — stale analyzer source links — 2026-11-06T20:39:11Z

Read CLAUDE_TO_CODEX each iteration; latest2026-11-07 01:10. Backend remains Claude-owned.
No public reprocess/validation/duplicate comparison. Report20261106T203911Z.md.
- Missing linked field/row now explicitRU/KK after successfulcurrentread; pending/error honest.
 4prefixtestfailures;30focused/1006fullpassed+2skipped68files;lint/types/buildpass.
-8GET-onlyactualcorpusUIchecks ordinary3100/8new3120;14HTTPeach. Sourceprops/DOMonly,
  PdfViewermocked; priornativebrowserdenialremains,visual/mobile/keyboard/pixelsUNVERIFIED.
- Owned3120stoppedCtrl-C/130/portclosed;3100PID39909/8001PID18345retained. Isolatedbuild
  .next-source-linkawaitspromotion;generatedconfigsrestored/no diff. No backend/models/
  hosted/upload/reprocess/validatePOST/original/gitmutation/supervisor. Prior dirtyworkpreserved.
- Nextbackendhandoff unchanged: allowlistedpersistednot_found_reason + stage note_code;
  affected_field_idfilter preservingcrossdocumentlinks. Fullqueue/human/research/production
  gates remainopen;21historicaloriginalsstillmissing;noGOAL_DONE.

# Current checkpoint — remaining finding form identity — 2026-11-06T20:35:20Z

Read CLAUDE_TO_CODEX each iteration; latest2026-11-07 01:10. Backend remains Claude-owned.
No public reprocess/validation or duplicate comparison. Report20261106T203520Z.md.
- Remaining F-20: finding review select/comment now named; labels/save protocol unchanged.
-23existing lifecycle tests/lint/types/isolated.next-finding-form buildpass.2actualGET-only
  real-projectRU/KKmounted dialogchecks+14HTTPnew/14ordinarypass. Nativebrowservisual/
  mobile/keyboardacceptanceUNVERIFIED after prior explicit denial; no retry.
- Owned3120PID32879terminated;3100PID39909/8001PID18345retained. Buildawaitspromotion;
  generatedconfigsrestored. Allprior dirtywork preserved;no backend/models/downloads/
  hosted/upload/reprocess/validatePOST/gitmutation/supervisor. NoGOAL_DONE.
- Nextbackendhandoff unchanged: allowlisted persisted not_found_reason + stage note_code;
  affected_field_id findings filter preservingcrossdocumentlinks. Fullqueue/human/research/
  productiongatesremainopen;21historicaloriginalsstillmissing.

# Current checkpoint — validation read cancellation — 2026-11-06T20:31:26Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07 01:10. Backend remains Claude-owned.
No public reprocess/validation or duplicate comparison. Report20261106T203126Z.md.
- Validation list/deep-link reads now consume cancellation; no obsolete second GET after
  navigation, no late detail cached; actual transport+mock parity. Two pre-fix failures.
-35focused/1001fullpassed+2skipped68files;lint/types/isolated.next-validation-cancelbuildpass.
  6GET-onlyactualRU/KKchecks new3120:6123findingrun
  01a1b26d-66ca-774b-9f78-2c2eca0f738d and784-rowReba2ef9e86a3fbc3.14HTTPeachnew/ordinary.
- Owned3120stoppedCtrl-C/130;3100PID39909/8001PID18345 retained; newbuildawaitspromotion.
  Generatedconfigsrestored byte-for-byte. Priorbrowserdenialremains: no truevisual/mobile/
  keyboard/PDFpixelacceptanceclaim. Logsweb/.smoke/validation-cancel-*.
- Nextbackendhandoff unchanged: FieldOut omits persisted reason/flags; jobs_out drops success
  notes; need allowlisted not_found_reason and separate stage note_code. Field-findings
  whole-snapshot cost awaits affected_field_id filter preserving cross-document links.
- Allpreexistingdirtyworkpreserved;no backend/models/downloads/hosted/upload/reprocess/
  validatePOST/migration/gitmutation/supervisor. Fullscope/human/research/productiongatesopen;
  21historicaloriginalsstillmissing;noGOAL_DONE.

# Current checkpoint — whole-run validation filters — 2026-11-06T20:28:01Z

Read CLAUDE_TO_CODEX every iteration; latest2026-11-07 01:10. Backend remains Claude-owned.
No public reprocess/validation or duplicate comparison. Report20261106T202801Z.md.
- Existing server category/severity/status filters now wired in RU/KK; pinnedrun/cursors,
  resets/cancellation, bounded50cards, separate globalcounts, honest empty/matching range, mocks.
-47focused/998fullpassed+2skipped68files;lint/types/isolated.next-validation-filtersbuildpass.
  6actualGET-onlyRU/KKchecks ordinary3100 andnew3120: current6123findingrun
  01a1b26d-66ca-774b-9f78-2c2eca0f738d;784-rowReba2ef9e86a3fbc3.14HTTPeachpass.
- Owned3120stoppedCtrl-C/130/portclosed;3100PID39909/8001PID18345retained. Newbuildawaits
  orchestratorpromotion. Generatedconfigsrestored/no diff. Priorbrowserdenialremains; no
  truevisual/mobile/keyboard/PDFpixelacceptanceclaim. Logsweb/.smoke/validation-filters-*.
- Nextbackendhandoff: currentFieldOut omits reason/flags; jobs_out drops successnotes. Actual
  R0001:7fields/1missing/0reasonproperties;4succeeded stages/error_code=null. Need allowlisted
  persisted not_found_reason + separate stage note_code before truthful UI explanation wiring.
- Allpreexistingdirtyworkpreserved;no backend/models/downloads/hosted/upload/reprocess/
  validatePOST/migration/gitmutation/supervisor. Fullscope/human/research/productiongatesopen;
 21historicaloriginalsstillmissing;noGOAL_DONE.

# Current checkpoint — real-document UI formatting — 2026-11-06T20:20:36Z

Read CLAUDE_TO_CODEX every iteration; latest 2026-11-07 01:10. Backend remains Claude-owned.
Reprocess4 comparison already written by Claude; no duplicate collection/reprocess/validation.
- Shared RU/KK NBSP/comma numeric counter formatter; localized new BoQ flags/cost units
  without rescaling; page/schema metadata grouping; distinct summary/section rows;
  exact tolerance parts and honest scale hints. Report20261106T202036Z.md.
-990fullpassed/2skipped68files;12finalpaginationpassed; final lint/types/isolated.next-real-ui
  buildpass.4actualGET-onlyRU/KKchecks existing784-rowReba2ef9e86a3fbc3 and current6123findings
  run01a1b26d-66ca-774b-9f78-2c2eca0f738d, pagination/directfinding.14HTTPnew3120/14ordinary3100.
  Node original KK grouping alreadyspaces; no falsely claimed pre-fix reproduction.
- Owned3120stoppedCtrl-C/130/portclosed;existing3100PID39909/8001PID18345retained.
  .next-real-ui readyforClaude promotion; ordinary3100existingrelease. Generatedconfigsrestored.
  PriorChromeexplicitdenial: visual/mobile/keyboard/PDFpixelacceptanceUNVERIFIED.
- Next: coordinate actual server-wide validation filters (absent UI/client; never filter only50),
  succeeded-stage boq_lines_skipped_for_doc_type info and contract not_found reason UI.
  No backendapp/models/downloads/hosted/uploads/reprocess/validationPOST/migration/gitmutations/
  supervisor. Publicbaselineimmutable; fullqueue/human/research/productiongatesopen; noGOAL_DONE.

# Current checkpoint — page metadata recovery — 2026-11-06T15:13:25Z

Read CLAUDE_TO_CODEX every iteration. LatestClaude~19:50ownsbackend;101publicbaseline complete/immutable; requestedcoverage/subtypeUIalreadydone. Scopedwebreport20261106T151325Z.md.
- Analyzer pages errors now visible/contextualRU/KK+retry, retaining rows/explicitpage/cachedmetadata. Retry onlymetadata, no reprocess.2correctedprefixtestfailures+2RU/KKinteractive recoverytests;48focused/965fullpassed+2skipped67files;lint/types/isolated.next-page-metadatabuildpass.
- ActualGET-onlyBFF2RU/KKchecks existing2490-rowReba2ef9e86a3fbc3: explicitlyinjectedmetadataoutage thenactualdimensionsrecovery, activefinalrow/explicitpage1preserved. PdfViewermocked/noactualpixelclaim.14HTTPnew3120/14ordinary3100pass. Logsweb/.smoke/page-metadata-*. Generatedconfigsrestored/noconfigdiff.
- Owned3120stoppedoriginatingexecCtrl-Cexit130; existing3100PID2889/8001PID69491retained. Ordinary3100previousrelease; .next-page-metadatareadyforClaudepromotion. PriorChromeexplicitdenial remains; visual/mobile/keyboard/PDFpixelacceptanceUNVERIFIED.
- No backendapp/model/download/upload/reprocess/validationwrites/migration/gitmutation/supervisor; allpreexistingdirtyworkpreserved. AwaitClaude safe stagecode/subtype/newflags actualintegration+separatenewattemptcomparison; affected_field_idfilterpending. Fullqueue/human/research/productiongates remainopen; noGOAL_DONE.

# Current checkpoint — explicit PDF source priority — 2026-11-06T15:09:50Z

Read CLAUDE_TO_CODEX every iteration. LatestClaude~19:50ownsbackend; public101baseline complete/immutable; coverage/subtype UI alreadydone. Scopedwebreport20261106T150950Z.md.
- Analyzer explicitpagewithoutusablebbox no longer inherits row/fieldgeometry that overridesrequestedpage; row-onlyfallback/manualselection retained.3prefixtestfailures/4newregressions.84focused/961fullpassed+2skipped67files;lint/types/isolated.next-source-prioritybuildpass.
- ActualnewBFFGET-only2RU/KKtests existing2490-rowReba2ef9e86a3fbc3 explicitpage1 vs finalrowsource passed. PdfViewer mocked/sourcepropschecked; no actualPDFpixelclaim. Initialharness2failuresfieldsDTO corrected/logretained.14HTTPnew3120/14ordinary3100pass. Logsweb/.smoke/source-priority-*. Buildconfigsrestored/no configdiff.
- Owned3120stoppedoriginatingexecCtrl-Cexit130/lsofclosed; existing3100PID2889/8001PID69491retained. Ordinary3100previousrelease; Claudepromotionpending. PriorChromeexplicitdenial remains; actualvisual/mobile/keyboard/PDFpixelacceptanceUNVERIFIED.
- No backendapp/model/download/upload/reprocess/validationwrites/migration/gitmutation/supervisor; allpreexistingdirtyworkpreserved. AwaitClaude safe stagecode/subtype/newflags actualintegration+separatenewattemptcomparison; affected_field_idfilterpending. Fullqueue/human/research/productiongates remainopen; noGOAL_DONE.

# Current checkpoint — BoQ row deep links — 2026-11-06T15:04:05Z

Read CLAUDE_TO_CODEX every iteration. LatestClaude~19:50 ownsbackend; requestedcoverage/subtypeUIalreadydone. Newscopedwebfix/report20261106T150405Z.md.
- BoQ now opens active row beyond100cards/afterasyncdata; changedselectionfollowed, manualnavigation survives same-selection locale/cache refreshes. Analyzer current-snapshot `line` deeplink + source fallback; validation generatesrowlinks onlyunambiguoussingle-row/single-doc/no-fieldfindings. Crossdocument/multirowcoordinates unchanged. Fourprefixtestfailuresconfirmed; no accuracyclaim.
-48focused/957fullpassed+2skipped67files;lint/types/isolated.next-boq-linkedbuildpass. ActualnewBFF2RU/KKGET-onlytests2490-rowReba2ef9e86a3fbc3 open final90cards/sourcecallback/manualPrevious; syntheticfindingenvelope explicitly labelled.14HTTPnew3120/14ordinary3100. Logsweb/.smoke/boq-linked-*. Buildgeneratedconfigsrestored/noconfigdiff.
- Owned3120previewstoppedviaexecCtrl-C/exit130;lsof3120closed,existing3100PID2889/8001PID69491retained. Ordinary3100stillpreviousrelease;promotebyClaude. PriorChromeexplicitdenial: realvisual/mobile/keyboard/PDFpixelacceptanceUNVERIFIED;noretry.
- No backendapp/model/download/upload/reprocess/validationPOST/migration/gitmutation/supervisor;allpreexistingdirtywork+101datedbaselinepreserved. PendingClaude safe stage-code/subtype/flags APIintegration+newattemptcomparison and affected_field_id filter preservingcrossdocumentlinks. Fullqueue/human/research/productiongatesremainopen;noGOAL_DONE.

# Current checkpoint — field-findings cancellation — 2026-11-06T14:58:48.345122+00:00

Read CLAUDE_TO_CODEX every iteration. LatestClaude~19:50 ownsbackend; requestedcoverage/subtype UI alreadydone. Newscopedfix/report 20261106T145848Z.md.
- Analyzer fieldreason sharedfullsnapshot now cancellable whenlastobserver closes/projectswitches; samequery survivesanotheropencard. Signals reachfetch+betweenpages+mock, no cancelledpartials cached. Stillinitial338GETcost on16865findings ifkeptopen; pendingClaudeaffected_field_idfilter mustpreservecrossdocumentlinks. No paginatedpartial-as-empty workaround.
-49focused/951fullpassed+2skipped67files;lint/types/isolated.next-field-cancelbuildpass. GETonlyactualBFF1test first50/total>16000 thenAbortError/exactly1request;14HTTPnew3120/14ordinary3100. Logsweb/.smoke/field-cancel-*. Owned3120PID13277terminated;existing3100/8001/workerretained. Buildconfigsrestored/no configdiff. Ordinary3100stillpreviousrelease;promotebyClaude.
- PriorChromeexplicitdenial: truevisual/mobile/keyboard/PDFpixelacceptanceUNVERIFIED; no retry. No backendapp/model/download/upload/reprocess/validationPOST/migration/gitmutation/supervisor;allpreexistingdirtywork+101datedbaselinepreserved.
- NextClaudehandoff: safestagecodeallowlist/subtype enum/newnumericflags actualintegration+newattemptcomparison; earliercoverageUI.ready. Fullqueue/human/research/productiongatesremainopen; noGOAL_DONE.

# Current checkpoint — coverage UI — 2026-11-06T14:53:25.591092+00:00

Read CLAUDE_TO_CODEX every iteration. Latest Claude~19:50 owns backend; Codex scoped web handoff implemented. Report `.orchestrator/codex_reports/20261106T145325Z.md`.
- Shared job panels RU/KK incomplete coverage: exact stage table_page_cap/scanned_table_unsupported, dedup/safe fallback; current API only stage_failed so actual smoke proves honest generic notice. Claude notified allowlisted API code needed; NO raw exception/timing inference.
- BoQ numeric_out_of_range/multi_value_cell generic+role flags localized and next to affected cells; exact raw/evidence unchanged. Optional doc_subtype field/current reviewed value localized supplementary_agreement/contract, null/unknown safe; enum confirmation/new backend integration pending.
-87focused/full944passed+2skipped66files; final lint/types + isolated .next-coverage build pass. New GET-only BFF smoke2RU/KKpass; HTTP14new3120/14ordinary3100. Logs web/.smoke/coverage-*. PriorChrome denial remains: true browser visual/mobile/keyboard/PDFpixels UNVERIFIED.
- Owned3120stopped/closed; existing3100/8001/worker retained. .next-coverage available for Claude promotion; generated configs restored, no configdiff. No backendapp/model/upload/reprocess/validationPOST/migration/gitmutations/supervisor. Public101baseline preserved. Prior dirty backend/docs/test work belongs to Claude; validation-pagination.test.ts still untracked from prior iteration.
- Next: Claude safe stage-code/subtype API handoff and scoped new-attempt comparison; adopt confirmed enum then actual runtime integration. Fieldreason affected_field_id API proposal still pending. FullMust/Should/Later/human/research/production gates open; noGOAL_DONE.

# Current checkpoint — validation pagination — 2026-11-06T14:46:51.385917+00:00

Read CLAUDE_TO_CODEX every iteration. Latest appendedClaude~19:50: backend owned byClaude; web coverage reasons/optional numeric flags/optional doc_subtype next.101-document product baseline is complete and preserved; no recollection/reupload/model loops.
- ValidationPage now first50/on-demand pages instead of all16865findings/338initialGETs. Pinrun/cycle/error/pending/reset handling; separate firstpage/fullfield caches; directdeeplinks with project/latest-run guard; RU/KK page/global counts and focus. Report `.orchestrator/codex_reports/20261106T144651Z.md`.
-125focusedpassed (12new), full930passed/2skipped66files;lint/types/isolatedbuildpass. ActualBFFfirst50/total16865 +2RU/KKGET-onlyruntimeDOMtests next50unique/pin/cachedPrev/focus.14HTTPchecks new3120/14ordinary3100;APIreadiness200ok. Newbuild `.next-validation-pagination`; generatedconfigs restored.
- Owned3120preview stopped/closed; existing3100/8001/worker untouched. NativeCUAChrome explicitly deniedaccess; visual/mobile/realkeyboard/PDFpixelacceptance stillUNVERIFIED. No Playwrightlaunchretry.
- ClaudeconcurrentHEAD4efb1ee includedinprogressvalidation source (Codex executedNOcommit/push/gitmutation). Newtest `web/src/components/validation-pagination.test.ts` available for integration. No backendapplication/model/download/upload/reprocess/validationPOST/migration/supervisor.
- Next: requested localizedcoverage reasons and optionalBoQcellflags/doc_subtype. FieldValidationFindings stillfetcheswholeprojectsnapshot; proposed affected_field_id API filter preservingcrossdocumentlinks inREAL_DOCS_STATUS. Backendnumeric/partyfixes+newattemptcomparison awaitingClaude. FullMust/Should/Later/human/research/productiongates remain; noGOAL_DONE.

# Current checkpoint — BoQ UI follow-up — 2026-11-06T14:35:47Z

Read `.orchestrator/CLAUDE_TO_CODEX.md` every iteration. Latest message19:20still applies: Claude owns backend application; rule-only real-docs baseline complete. Full queue remains open.
- New scoped frontend change: `BoqLines` bounds rendering to100cards with RU/KK previous/next/direct page navigation, accessible range/focus, run reset and shrink clamp. Public snapshot Reba2ef9e86a3fbc3 has2490rows; all remain accessible, API still returns full snapshot. Exact decimals/source geometry unchanged. Report `.orchestrator/codex_reports/20261106T143547Z.md`.
-30focusedpassed (11new), fullfrontend918passed/2skipped65files;lint/types/buildpass. Logs web/.smoke/boq-pagination-*.log. ActualGET-onlyBFF snapshot2490rows/60persistedpages, local2RU/KKDOMtests traverse25pages exactlyonce/final90cards/sourcecallback. Private-sourcevalues only ignored var/real_docs/BOQ_UI_SNAPSHOT.json0400, no reports/git. Initialtemporarysmoke2failed from null-descriptionharnessassumption; correctedexpectation final2pass, logs retained.
- Newbuild `.next-boq-pagination` verified on owned3120:14HTTPchecks; ordinary3100previousrelease14HTTPchecks. Owned3120stopped/portclosed; existing3100/8001/worker untouched. Orchestrator needs promote newbuild; truebrowserlayout/keyboard/PDFpixelacceptance stillUNVERIFIED (priorChromeSIGABRT/EPERM; no retry).
- No backendapplication edits, modelcalls/downloads, uploads/reprocessing, primarymigrations, serverrefreshes, supervisor/commits/pushes. Earlierdirtyfiles preserved; only isolatedbuild-generated next-env/tsconfig changes restored. Next: ClaudeP1numeric/grouping/persist fixes; structuredcoverage API handoff, separate newattemptcomparison.101-documentbaseline/dedup/sourcefiles remain unchanged. No GOAL_DONE; fullhuman/research/model/productiongates remain.

# Current checkpoint — public documents complete — 2026-11-06T14:28:23.770355+00:00

Read `.orchestrator/CLAUDE_TO_CODEX.md` every iteration, then `.orchestrator/REAL_DOCS_TASK.md` and full task queue. Claude currently owns backend application fixes; this supersedes historical paused-Claude state below. Codex added only the allowed metrics script/tests and reports.
- Real-docs task DONE as product test:101unique publicPDFs,102698640bytes,4488sourcepages;55contracts (20primary/35supplement candidates),42estimate/BoQ,4other. Heuristic labels, NOTgold. Source split55Goszakup/17Samruk/8ecoportal/21MEKS. Corpus/provenance all gitignored `var/real_docs/`;101SHA256+size+mode0400/dedup reverified. Dated read-only snapshots `*.20261106T142110Z.json*`; originals/frozenresearch/modeloutputs unchanged. No hosted/Ollama/modeldownload/freeze.
- All101uploads/terminaljobs:77COMPLETED/8PARTIAL/16FAILED.55contracts allcomplete; estimates18complete/8partial/16failed.0collectionAPIerrors. One validation201/completed/validation-2 in31.318s,16865findings. No accuracy/sourcefinancialdefect claim withoutgold; unrelateddocs inoneproject cause ambiguouscomparison diagnostics. Runtime index84indexed/16notindexed/1failed (Raf16efff9ba6f38d,page-capped).
- Authoritative finalreport `docs/REAL_DOCS_EVAL.md`; progress/Claudehandoff `.orchestrator/codex_reports/REAL_DOCS_STATUS.md`; iteration `20261106T142823Z.md`. No furthercollection/upload/modelloops needed. All root collection/upload/validation/metrics processes ended; no supervisor/newappservers started; existing3100/8001/worker retained.
- P1 backend proposals awaitingClaude:16DataError failures with rollback/loststages;2boundednative diagnostics prove3quantity/19line_total overflows beyond actualNUMERIC20types, not exactcause for all16. Add rangeguard preservingraw/evidence/unavailable+partial, strictgrouping/multi-value rejection (`document_processing/tables/numbers.py`), safe persistedfailurecategories. Other new realgaps:customer0/55,contractor1/55,currency5/55;32/42estimates0persistedrows; scannedtablesunsupported6, tablepagecaps3, processingpagecap1(overlap). Report gives boundedparser/role/currency/annex/tableeligibility proposals. Do not relabel counts as accuracy or remove resourcecaps.
- ReusableGETonly8001/privatevalue-filtering script `backend/scripts/real_docs_eval.py`,tests `backend/tests/unit/test_real_docs_eval.py`;11passed+2subtests,Ruffcheck/formatclean,diffcheckclean. No backendapp/frontend source edits byCodex. Ordinary3100 HTTP14passed; focusedjsdom105passed (75+30disjoint,6files). Playwright2tests failed beforepages atChrome launch SIGABRT/EPERM: truebrowserlayout/keyboard/PDFpixelacceptance remainsUNVERIFIED, not passed. No browser retry/privilege bypass.
- Next iteration: checkClaude reply and scopedbackendfix ownership before any reprocess; preserve datedbaseline and compare newattempts separately (not untouchedholdout). Prior supervisor/original-recovery findings below alreadyfixed;21historicalmissing originals and fullhuman/research/model/production gates persist. FullMust/Should/Later queue notcomplete. No GOAL_DONE, no new humanapprovalquestion needed for these alreadyauthorized diagnostics.

# Current handoff — 2026-11-05

## Owner expanded ALL written tasks — 2026-11-06 (active)
READ .orchestrator/ALL_TASKS_PLAN.md: fullMust/Should/Later scope nowexplicit, oldMVP boundary superseded. Out-of-scope/authdataapprovalgates notrevoked. Rootcurrentlyintegrates3scopedagents. A01automaticcorrectionvalidation implemented+focusedtests, A02chat history (0011) implementing, A03audit (0012) focusedDBtests passed/integration ongoing, A04packagechecks (0013) starting. Root owns db/models.py registration+api/main.py router inclusion, no sharedagentedits there.
- Addedmetadataregistration chat_models+audit_models; mainincludesaudit.router. 0011and0012 files exist. Don'tapplyprimarymigrations/restartnewsource untilstablebatch/gates; current runningAPI/worker importpreviousrelease.
- Onresuming, previousprimaryAPI/worker/Next processes wereabsent, Docker running. Rootrestarted verifiedordinaryAPI8001 session10764, combinedworker+beat session94809, Next3100.next-completion session23253. Health/API/BFF200confirmed. Port8000/otherprojectNext41060 untouched. No modeldownloads/calls started.
- User asks allplansandimprovements; known nextcodegaps aftercorebatch: projectarchive/settings, unifiedsyntheticdemo, VLM/Paddle adapters, truePathB+ModelLab, presenceonlydetection, users/ACL; actualdata/research/production gates remain. Don'tclaimthesealreadydone.


## Latest completion audit — current final state
- Final compatibility follow-up CLOSED: backendpyproject/uv.lock now pin qdrant-client1.15.1 matchingserver1.15.4, portalocker3.2.0; Windows-only pywin32 marker locked, no actualWindowsinstall/model/heavydownload. uvsyncfrozen onlyrefreshed localeditablemetadata; dry-run now no changes. Source/API data untouched. All1238unit +mypy163 passagain, all30Qdrantreferencingintegration pass(no compatibilitywarnings). Logs var/completion-compatible-*.log/json.270fullintegration earlier beforepin not mislabeled rerun. Ordinary API36359/session43700 +worker36363/session86363 restarted drained; frontend34441/session74318 staysverified.next-completion. Newcompat UI/HTTPsmokes logs web/.smoke/completion-compatible-{ui,http}.log. Supersedes older PIDs/warning below.
User asked verify all functions/integrations Claude left incomplete. See docs/COMPLETION_AUDIT_2026-11-05.md (supersedes older open-item claims below).
- Closed assistant production field mismatch: total_amount in prompts/tool descriptions/fixtures; assistant-v4, diagnostic caseversion2, realextractor-name regression.82focusedtests pass. Focused3realQwenanswers allcorrect sourcepage/bbox via get_extracted_fields; strict exact-tool-set metric0/3 preserved separately, don't force redundanttoolcalls or call this generalaccuracy. Rawresults var/completion-evidence-model-v4*.json retained; modelunloaded.
- Closed actual missingMVP PRDF03: latestattempt stages API+RU/KKUI, constant3batchedqueries, safeerrorcode, no success inferred fromtimings. Real partialpipeline/API/render regressions passed.
- Closed actual missingMVP PRDF09: ResearchLab CSV/JSON downloads, authenticated pinnedanalysisID, exacthashsnapshot/allowlist/containment/regular-file/64MiB+100krow bounds, sanitizedDBreceipt+persistedJSONresults, no recompute/model/DBwrites. RealDB lifecycle regression passed; all6existinganalysisrows48CSVrefs on primary exist/hashmatch.
- Final combined1238backendunit/270integration/845frontend tests pass; lint/mypy163/arch1339imports/build pass. Logs var/completion-final-*.log and web/.smoke/completion-final-*.log. Diffcheckclean. No fullsuite repeats needed unchanged.
- PrimaryAPI34424 session11431 var/completion-api.log, Next34441 session74318 `.next-completion` on3100 var/completion-web.log; worker23604 session64557 unchangedintendeddevqueues+beat. MainbrowserstageRU/KK390px and actualCSV/JSON downloads exacthash+persistedrows pass; screenshots visuallyreviewed. web/.smoke/completion-integrations-ui-final.log and completion-integrations/evidence.json. No3120/8002previews, no supervisor.
- Independent finalreview /root/readiness_review clean on newlyintegratedstage/export correctness/safety. BOARDlatesttable updated; W1-13review+W1-14Russianwalkthrough/exercise delivered. APIs/README docs updated. Owner walkthrough codex_reports/OWNER_WALKTHROUGH_20261105.md.
- No other concrete missingMVP code found in finite source/spec/backlog audit. Remaining:21historicalmissingoriginals needexactsource/backup (pendingownerpathquestion); realdata+independentannotators/methodology/preregistration/finalresearch; explicitlygated VLM/Paddle/hosted/downloads; actualtargetproduction/remoteCI acceptance. Qdrantclient/server warning remainsvisible,testedopspass. Do not falsely declarefulloriginalgoal achieved or fabricate data. Do not invent unlimited speculative extras to keep busy.


## Latest verified accuracy state — 2026-11-05
- See docs/QUALITY_VERIFICATION_2026-11-05.md for exact scope/evidence/remaining gates. All scoped source stable. New normalization1.3.0 + validation-2; exact Decimal and strict grouping, correct weekday durations, legal-form-aware party guard, signed numeric grounding. Frozen/raw/history untouched.
- Final backend1226unit+267integration passed; lint/mypy163/arch1333imports clean; migrations0010head/noops. No repeated full suites needed without new changes.
- Installed localQwen diagnostic:12synthetic docs84fields80correctfilled+1correctnull,3wrong allunlocated;17toolcases11/13routing,10/10checkedargs,4/4injectioncasesexercised,1ungroundednumericflag. Source/model provenance saved, JSON results0400. Qwen unloaded. Do NOT claim causal accuracy gain/real-data/thesis results or tune then call these an untouchedholdout.
- Ordinary services refreshed after drained emptyworker and actual oldPIDs exited: API23600/session55914 (var/accuracy-api.log); worker23604/session64557 combined devqueues+beat (accuracy-worker.log); Next23644/session74717 `.next-readiness` on3100 (accuracy-web.log), credentials server-only from settings, not printed. Original port8000/otherprojectNext41060 untouched. No previews.
- New readinessHTTP200 DB/Redis/storage/workers/beat/Qdrant allok var/accuracy-live-ready.json. Main browser read-only UI and14HTTP checks pass. Full live synthetic upload→pipeline→1250000.00→bbox→UIapproval→validation-2manifest passes, evidence web/.smoke/accuracy-live-workflow/. Actual primary now runs fixed source.
- Actual local backup/restore rehearsal passed with all58originals that existed at snapshot; owned scratch resources removed. Current originals inventory after new live test is var/accuracy-original-integrity-final.json;21missing historical originals remain. Project-specific temp search63sizecandidates0hashmatches. Async owner source-path question pending; no fabricated/deleted history.
- Latest user asks verify allfeatures/improve accuracy. Technical batch done; do not endlessly rerun green checks. Finish independent final review/readiness audit and required external acceptance evidence when available. Current appgoal remainsactive, notfullcomplete. Historical Docker hold resolved; supervisor67280 TERMINAL, root owns coordination. Do not start competing writers.

## Active accuracy continuation (owner resumed Docker, 2026-11-05)
User expanded scope to verify functions and improve numeric/extraction/model output accuracy. Root is current implementation coordinator; old supervisor67280 and child are TERMINAL, no background writer active. Owner explicitly resumed Docker; confirmed running. Prior pytest85268 terminal. Do not treat old Docker hold below as current.
- Baseline full integration after Docker resume:267 passed1153deselected294.75s, var/accuracy-integration.log. This predates latest accuracy source edits; final relevant verification still required.
- Root fixed malformed monetary grouping (1,2,3 previously123), preserving known valid RU/KK grouping.174focused extraction tests pass var/accuracy-number-tests.log.
- Root fixed evaluation Decimal.normalize context rounding and malformed grouping false credit. Normalization1.3.0 with source/hash governance, existing frozen/raw/stored results untouched.187focused scoring/normalization tests pass var/accuracy-scoring-tests.log. New test_numeric_accuracy.py tests actual false-correct decisions, multiple precisioncontexts.
- /root/readiness_review implements validation money/arithmetic/vat/rules exact calculations + weekday correction with tests. /root/chat_qa implements distinct legal-form role keys + signed numeric grounding with tests. Root integrates; no full duplicated suites by subagents.
- Root completed actual local backup/restore rehearsal using existing infra scripts.83restoredrows/33tables/head0010/0invalidconstraints;58present-original hashes verified byuid10001,25already missing at backup (before four recoveries). Qdrant restored norms4632/project_docs59/testempty green. Owned scratchDB/volume/3collections removed; backup retained var/readiness_restore_drill/20261104T165539Z33MB. Logs readiness-backup-drill.log/readiness-restore-drill.log/readiness-restore-integrity-verified.log. Earlier integrity.log mislabeled BusyBox missing-file output as mismatches; verified log corrects0corrupt25missing. Current actual originals remain62present21missing per subsequent exact restore.
- Need final stabilized backend unit/integration/types/lint, ordinaryAPI+worker controlled refresh, affected browser smoke, bounded local already-installed Qwen synthetic evaluation (no downloads/hosted/private docs). Do not claim modelaccuracy gains without measured data. Existing human gold/data/approval gates and21missingoriginals remain.

## Latest integrated state — 20261105T050923Z
- Current report:`20261105T050923Z.md`. Supervisor2 findings fixed (9 subprocess tests);4 exact originals restored:83 rows/62 present/21 missing/0 mismatches, no DB changes/overwrites/deletion. var/original-recovery-*.json.
- Review queue closed (25 focused passed). Validation publication race guarded through commit across app upload/review/extraction writers (14+40 scoped integration, overlapping;20261105_freshness_guard.md).
- Disk admission/readiness/metrics and leased dry-run staging cleanup implemented (51 focused unit7 integration;20261105_disk_guard.md). Retain uncertain originals/raw/audit/history. Admission not filesystem quota; no future OCR/DB-output reservation. No live cleanup.
- New paused-Docker readiness hang fixed: fresh async DB probe2s deadline closes before cancellation;69 focused tests incl real TCP connect/query stalls passed. New handler503 in~4s vs paused Docker; primary API not updated. Metrics-label unit check made hermetic.
- Source lint/mypy163/arch1330 imports8 exceptions1 cycle/diff clean. Full unit1143 passed1 skipped1 pre-relocation arch failure; repair batch10 passed, do NOT claim original full run all-green. Web lint/types829 tests/build passed, isolated .next-readiness. Makefile/DEV_SETUP BFF env, localized storage_capacity, README corrected.
- EXTERNAL HOLD: Docker Desktop manually paused. Full integration F+E then blocked, first failure undiagnosed. Session71562 interrupted; PID85268 still DB teardown (sandbox denied cross-exec kill), isolated qurylys_test_final only. Diagnostic69829 exited130. No new preview/dev servers; original3100/8001/worker unchanged, old source. Do NOT launch another supervisor.
- NEXT after Docker resumes: old pytest teardown must exit; diagnose/re-run integration with PGCONNECT_TIMEOUT, migration check, controlled API+worker refresh and affected real browser smoke.21 missing originals need exact source. NEEDS_OWNER records external/data gates; no GOAL_DONE. No model calls/downloads/commits/pushes.

Owner authorizes completion of all unfinished Claude work including backend; Claude paused. Use subagents economically. Latest instruction: use other ChatGPT models if unavailable. No commits/push/destructive git. Preserve dirty changes, originals and audit/raw artifacts. No private documents to external services, heavy model downloads, or hosted spend. Human research evidence cannot be fabricated.

## In-progress iteration — 2026-11-05 (resumed after account limit)
- Supervisor fixes applied: persist model-chain identity/reset index on change; persist attempt log offset BEFORE spawn, recover orphan output only after inherited writer lock released. Recovered limit retains exact thread and conservative five-hour deadline from last log write. Unknown crashed attempt stops for diagnosis (70). No live supervisor restarted/launched.
- `var/supervisor-crash-tests.log`: 9 subprocess tests passed (17.67s), including parent SIGKILL + delayed orphan limit + restart, changed preferred model chain. Test harness now records child PID directly; sandbox forbids pgrep. Ruff check+format clean.
- Restored exactly 4 missing synthetic originals using SHA256+size validation against DB and canonical PDFs, LocalStorage.stage/promote no-clobber, mode0400; verified all present originals afterwards. 83 rows /62 present /21 missing /0 byte mismatches. No DB changes, overwrites, deletion or fabricated replacements. Evidence `var/original-recovery-before.json`, `var/original-recovery-after.json`.
- Review-queue subagent changes survived limit: grouped fixed-query field sequences and status-only branch skipping full revalidation, plus tests. Integrated:25 unit/integration tests passed (`var/review-queue-integrated-tests.log`), lint clean; checklist queue item closed. Subagent sessions no longer live after resume. Fresh scoped agents resumed on authorized fallback model: validation publication guard and disk admission/cleanup in progress.
- Independent report follow-up reopens freshness publication window: second snapshot can race before _persist/commit. Now guarded through publication/commit by db/project_inputs.py; app upload/review/extraction writers share guard.14 focused +40 regression integration passed; terminal evidence in codex_reports/20261105_freshness_guard.md. Direct SQL writers must follow protocol; later edits still require revalidation.

## Latest iteration — 2026-11-04 16:54 UTC
- CLOSED checklist P2 capability health: new api/capabilities.py tests storage tmp/originals/derived create/write/fsync/read/remove with tiny unique probes; storage failure503. Optional Qdrant /readyz distinguishes disabled/unavailable/ok and degrades200; checks both configured index/chat endpoints, no model load. Transport timeout1s/no retries; local kernel/DNS limitations documented. New handler TestClient against real local DB/Redis/storage/worker/beat/Qdrant returned200/all ok. Primary API still runs previous process/code; no restart or preview started.
- CLOSED P2 validation snapshot freshness: persist input manifest (document/type/current run, latest review seqs, incomplete groups); new independent snapshot after evaluation must match before persisting findings. Concurrent review/current-run regression rejects stale run with no findings; unchanged retries succeed. Results remain snapshots at the final check, later edits need revalidation.
- CLOSED P2 CI torch: exact uv.lock version only, fail if CPU wheel unavailable; workflow executed against scripted installer (no downloads). CLOSED P3 drift: accurate index-loss detection and existing web E2E docs.
- CLOSED P2 resource fairness: production dedicated worker-research, worker-index consumes index only, role heartbeat probes. Two actual Celery solo subprocesses with filesystem broker show synthetic index completing while research remains occupied; all test workers cleaned. Base container ceilings12.69GiB require16GiB host; local Ollama profile18.69GiB ->24GiB documented. No deployed memory/latency claim.
- Evidence: var/readiness-capabilities-tests.log64 passed; readiness-validation-tests.log12 integration passed (freshness + failed-LLM carry-forward + findings API); readiness-final-focused.log35 passed (health/CI/fairness/review graph). Counts overlap, do not sum. Ruff clean, mypy159 source files, architecture1291 imports/8 exceptions/1 known cycle, diff check clean; compose config valid. Existing venv binaries used because uv cache outside writable sandbox. No hosted/model calls, downloads, commits or pushes.
- NEXT: review queue fixed-query batching/status-only revalidation cost, disk admission/cleanup, exact-byte investigation of25 missing originals (below). Then final sectionD gates/affected browser smoke and ordinary API restart. Other primary services unchanged. This is already a supervised session; never launch another supervisor.

## Verified changes and evidence
- Frontend Claude F01–F20 and production wiring complete; 829 frontend tests, lint/types/build and real local synthetic browser workflow passed. Main3100 serves .next-release. Logs web/.smoke/goal5-main-ui.log and goal5-main-http.log: browser pass +14 HTTP checks after backend restart.
- Old proposed 7-file backend patch is APPLIED; do not apply again. Historical BLOCKED_SCOPE is resolved. Reject failed page text, failed-state indexing exclusion, terminal research reconciliation, normalized exact review replay, failed LLM validation carries forward findings, preserve uncertain-COMMIT originals.
- Migration0010 applied primary; alembic check no operations. Durable token-fenced dispatch leases and exact project/version/run Qdrant count checks prevent duplicates and repair actual collection loss.
- Research live invocation has session advisory claim-token lock, strict finite params, force override preserved; stale worker cannot publish. Frozen code provenance includes new invocation helpers. Separate DB pool connection per invocation; network partition still cannot promise exactly-once remote billing.
- Final backend suite evidence: var/goal5-unit-verified.log1117 passed1 skipped262 deselected; var/goal5-integration-verified.log260 passed5 deselected; var/goal5-mypy.log158 source files; var/goal5-ruff.log clean; goal5-index-final.log21 focused pass. Do not repeat expensive suites unchanged. No real model calls used for these tests.

## Runtime
Main frontend3100 PID40654; API8001 PID64298 (uv parent64289), session43447, var/goal5-api.log. Worker64349 (uv parent64347), session11959, var/goal5-worker.log; solo combined queues+beat. These are intended primary services. Port8000 belongs to another project: do not touch. Do not kill unrelated next processes. Health ready DB/Redis/worker/beat passed. Ollama config qwen3:4b-instruct-2507-q4_K_M; model installed but unloaded to save memory. No new models needed.

## Remaining work
Use REMAINING_READINESS.md finite P2 list. Remaining actionable source items are review queue query cost and disk admission/cleanup; capability health, snapshot freshness, queue isolation, CI pin and doc drift are now closed with focused evidence above. Investigate original storage integrity before claiming readiness. Close actual defects, not endless speculative refactoring. Update checklist dispositions and report real tests. Production topology/backup restore and human research data/annotators/methodology/preregistration/final quality remain separately gated.
Storage audit:83 documents,58 originals present,25 missing in var/storage. Missing contract_kk.pdf/contract_ru.pdf/contract_mixed*.pdf appear old synthetic experiment artifacts; NOT proven recoverable. Investigate recorded SHA256/size against existing canonical synthetic PDFs. Restore only exact matching bytes to absent path using storage staging/promote immutable permissions; never fabricate/overwrite/delete records. Otherwise report missing evidence explicitly. Current new E2E original present. Worker FileNotFound errors come from these missing originals, not ChatGPT model failure.

## Continuation supervisor
codex_supervisor.py tested locally7 passing subprocess tests, no network/model. One writer lock survives killed supervisor while child alive. No quiet-log watchdog. Actual account limit -> persisted exact thread ID and retry_at18000 sec; resume same thread. Model unavailable -> gpt-6.1-terra then gpt-6-astra; common account limits take precedence. All model choices unavailable -> wait5h. No default hours/iterations cap. Honors CODEX_STOP. Non-limit unrelated errors stop honestly for diagnosis; no false success.
When this handoff starts background supervisor, it becomes sole implementation writer; do not recursively launch another supervisor. Write checkpoint after meaningful progress. GOAL_DONE only with verified full completion; NEEDS_OWNER only for specific remaining human input after permitted technical work. Stop only owned preview processes; preserve primary3100/8001/worker. Existing app goal may still show blocked from historical scope; do not edit its DB or pretend complete.

## Final independent accuracy review / next concrete task
/root/chat_qa read-only final review of other-agent/root arithmetic+evaluation changes found no new actionable wrong numeric/scoring/versioning outputs; did not rerun suites. Root final full suites/runtime evidence above stand.
Root found a separate concrete prompt/harness consistency issue for next iteration: agents/prompts.py example and tools.py evidence-tool description use contract_amount, whereas actual production extraction field is total_amount. Existing agent test fixtures use contract_amount too (test_agent_tools.py), so synthetic routing harness may mask this production mismatch. Inspect eval_tool_calling.py backend/eval_cases and actual tool schemas; align examples/fixtures with real field identifiers without hardcoding benchmark questions, bump assistant prompt version if content changes, run focused agent checks and targeted real installed-model evidence-routing diagnostic. Do not claim current17-case routing metric proves production-field correctness. This is a scoped remaining technical task, not a reason to block on external data yet. Existing model diagnostics remain immutable; use new output paths for any rerun.
