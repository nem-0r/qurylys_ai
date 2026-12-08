# Local vision building block (A07 partial)

Implemented on 2026-11-13: bounded PDF-region rendering and a local image request adapter.
This is **not yet wired into product jobs**. Missing-field request planning and deterministic
answer validation were added as pure functions in `extraction/vision/stage.py`. Immutable
local attempt envelopes are implemented in `jobs/vision_artifacts.py`; transactional extraction
publication and opt-in job invocation remain to be implemented. No installed vision model was
selected, loaded, downloaded or evaluated. There are no VLM accuracy results. This module is
not a Path B research runner and cannot turn a text-only experiment into Path B.

## Persisted post-LLM input snapshots — 2026-11-13

`jobs.vision_publication.snapshot_vision_fields` copies explicitly persisted supported
fields from one generation into the input contract, including `llm/vlm` methods.
Found predictions remain found and are excluded from the requested output schema;
their exact raw/normalized strings, structured values, method, flags and independent
text/OCR evidence remain part of the immutable source binding. Decimal strings are
not reformatted. Missing rows are not synthesized as `not_found`.

The current-state guard now validates the persisted set through this adapter before
comparing caller snapshots. Duplicate/wrong-generation fields, incompatible types,
contradictory status/value/evidence and inconsistent typed numeric/date columns
refuse as a group. Model-supplied `source=vlm` regions cannot become independent
text/OCR evidence through this adapter. Error messages contain no source values.

This supersedes the earlier rule/OCR-only input limitation below. It does not apply
manual reviews or enable a post-LLM job: any existing supported-field review still
refuses admission. Owning-job fencing, accepted-field publication and explicit
reviewed-state integration remain unfinished. No artifact format or validation
version changed: existing rule/OCR inputs retain the same serialization/validation;
new method values are explicitly bound into newly prepared inputs. No stored
attempts are rewritten or replayed. Synthetic artifact/ledger/admission tests use
mocked transactions; they establish neither PostgreSQL behavior nor model quality.

## Missing-state coherence — 2026-11-13

Validation version `vision-validation-1.1.3` refuses supported `not_found` snapshots
that contain raw/normalized values, located evidence or a normalized candidate.
Reasons and review flags alone remain permitted. A NULL value with residual
prediction data is not an unambiguous missing field eligible for model fallback.
This check runs during request planning and joined executor construction, before
a claim transaction or HTTP client is created, and again during answer validation.
The database publication guard already refuses unexpected persisted evidence; that
later refusal alone did not prevent an unnecessary model request.

Older validation envelopes are refused without rewriting stored evidence or
replaying a call. Synthetic regressions establish input refusal, including zero
claim transactions/HTTP requests for inconsistent constructed attempts; they do
not establish model accuracy or completed post-LLM/product-job integration.

## Shared product generation selection — 2026-11-13

`db.published_runs.published_run_query` now supplies the newest non-NULL job
publication pointer to Analyzer, assistant, validation's single-document loader,
vision admission, annotation assisted forms/new score snapshots, and indexing.
Validation's bulk snapshot retains the equivalent grouped DISTINCT ON query.
Index sweep correlation uses the same pointer rule. A newer stored extraction,
including a failed or detached attempt, does not replace the published prediction.
A newer job without a result retains the preceding published result; no pointer
means no current prediction. There is no fallback to newest stored extraction.

This supersedes earlier descriptions below of annotation/retrieval choosing newest
runs. Existing annotation score snapshots and immutable attempts remain unchanged;
only new reads/scores select the published generation. BLIND forms still never
invoke system-value loading. The vision guard deliberately retains its additional
newest-stored-run equality check as a conservative admission requirement; this
change does not loosen freshness checks or publish any vision candidate.

Owning-job integration, reviewed/post-LLM handling and accepted-field publication
remain unfinished. No API method, model call, migration or product invocation is
enabled. SQLite tests execute actual consumer queries, including a correlated
multi-document sweep expression. PostgreSQL API/index refusal regressions are
provided but runtime verification awaits available dependencies.

## Published-generation admission fence — 2026-11-13

Current-state admission now also requires the newest extraction generation to equal
the product's published generation: the newest processing job with a non-NULL
`current_run_id`, ordered by `created_at DESC, id DESC` for that document. This is
the selection used by analyzer, validation and assistant. A newer job without a
published result does not erase the preceding published generation. Existing active
job refusal remains in force. Missing, NULL, different-document and stale pointers
refuse before original/artifact I/O, under the existing shared input lock.

The latest-run requirement is retained too: annotation/retrieval still use newest-run
selection, so disagreement refuses admission rather than choosing a side or repairing
data. This is a conservative admission fence, not coherent product publication or
owning-job integration. No run, job pointer, prediction or historical receipt is
rewritten. Eight synthetic cases execute the actual pointer SELECT against a minimal
SQLite table; PostgreSQL locking/durability and real vision execution remain separate
acceptance requirements. New PostgreSQL regression cases are present but not executed
while dependencies are unavailable.

## Data flow and API

1. `document_processing.vision.render_vision_region(path, page_no, bbox=..., dpi=120)` reads
   one PDF page/region without modifying the original. Page numbers are one-based. The bbox
   uses displayed PDF points with page rotation applied, matching the PDF viewer contract.
2. Construct `inference.vision.VisionImage` from the returned PNG encoded with strict base64,
   plus page number, bbox and actual width/height. Its `sha256` identifies the exact PNG bytes.
   `render_version=vision-region-1.0.0` belongs to the raster result; consumers must retain it
   with source hashes when persistence is added.
3. Construct `VisionRequest(system=..., user=..., json_schema=..., images=(... ,))`.
   Its protocol version is `local-vision-1.0.0`. Images and PNG data are hidden in object reprs.
   A region describes **input coverage**, not proof that any returned value occurs there.
4. `build_guarded_vision_provider(config, ledger, base_url=..., project_id=...)` returns a
   `VisionGuard`; call `complete_structured(request)` and always `close()` in `finally`.
   The caller supplies the ordinary `LedgerWriter` (a DB ledger in application wiring).
   Each invocation uses the existing extraction-purpose ledger/error/usage mechanism.
   Raw answers are returned to the caller; this building block does not persist raw outputs.
5. The compatible HTTP adapter sends inline PNG content to `/chat/completions`. The wire
   format follows the [Ollama compatibility documentation](https://github.com/ollama/ollama/blob/main/docs/api/openai-compatibility.mdx).
   `json_schema` and explicitly selected `json_object` modes are supported. Automatic schema
   fallback is disabled: a rejected request produces one recorded failure, not another call.

There is deliberately no new job method, API endpoint, UI switch, model auto-selection or
automatic invocation. Existing rule/text extraction behavior is unchanged. The shared text
adapter retains its previous environment-proxy and schema-fallback defaults.

## Enforced bounds and refusals

| Input/resource | Bound |
|---|---|
| Network endpoint | Explicit numeric IPv4/IPv6 loopback HTTP(S); no DNS names, credentials, queries or fragments |
| Proxy/redirect/retry | Environment proxies off; redirects refused; no automatic retry or schema fallback |
| Hosted usage | Refused before HTTP client creation; no image-pricing approximation using text tokens |
| Raster | RGB PNG; each side <=2048 px; <=4 million pixels; <=4 MiB encoded PNG bytes |
| PDF source region | Finite, inside displayed page, each dimension >=1 PDF point and >=1 pixel at the bounded scale; 36..150 requested DPI, downscaled before raster allocation |
| Request images | 1..2 images, <=6 MiB combined decoded PNG bytes |
| Request text | Combined system/user/JSON schema <=16000 characters; schema name <=64 |
| HTTP response | <=1 MiB buffered body, checked while streaming for every HTTP status; no compression; malformed/oversized Content-Length refused before reading; cumulative timeout_s elapsed budget checked after headers, each chunk and EOF |
| Generation | Finite temperature 0..2, top_p >0..1, transport timeout >0..120 s, output 1..4096 tokens |
| Extra parameters | Only response_mode and optional integer context_tokens (1..32768) |

Requests are revalidated at the I/O boundary, including nested copies that bypass Pydantic
construction. PNG validation checks bounded base64, signature and header dimensions; it is not
a full integrity/security certificate for arbitrary PNG data. The intended producer is the
bounded PDF renderer. Local HTTP error bodies are omitted because they may echo image/text.
The inherited provider rejects reported context truncation; this is not a calibrated visual
token estimator. An image source bbox is never promoted automatically to located field evidence.

Native PDF parsing is still in-process: raster limits are not a CPU/RSS sandbox for malicious
PDF content. HTTPX timeouts bound transport phases, not an independent process wall deadline.
The vision adapter also measures cumulative elapsed time using a monotonic clock from
request send through response EOF. A slow trickle cannot reset this budget on every chunk;
an answer arriving at or after the deadline is refused, even when it is complete. The
check runs after headers, every observed chunk and EOF for all HTTP statuses. It closes
the response and records one private infrastructure failure with no retry. This is a
cooperative check: it cannot interrupt an active socket/system call, which still depends
on HTTPX's phase timeout; it is not a hard process execution deadline. There are no
background timer threads or model-server cancellation guarantees.
The local endpoint/model needs an owner-approved execution configuration; this code does not
prove the one-resident-model rule or allocate a model itself.

The vision transport requests `Accept-Encoding: identity` and refuses other content
encodings before decompression. It checks each incoming chunk against the cumulative
1 MiB response limit even if Content-Length is missing or falsely small, closes the
response on every exit, and never retries after refusal. The bounded body is decoded
only after reading succeeds. Oversize/encoding/length failures record one private
infrastructure failure in the ordinary guard ledger. The text adapter retains its
previous transport behavior via a shared send hook; this response bound is vision-only.
The limit bounds application buffering, not HTTPX/socket allocations or process RSS.
An oversized response is refused without returning a truncated model answer; artifact
persistence still separately enforces its128KiB raw-answer limit.

## Verification and remaining work

`extraction.vision.stage.build_vision_request(current, images)` returns a versioned
`VisionRequest` for supported contract fields explicitly marked `not_found`, or `None`
when nothing is missing. Fields absent from the snapshot are not implicitly missing.
Duplicate fields, mismatched types and not-found fields containing values are refused.
Found values are never included in the prompt. This function performs no I/O.

`validate_vision_answer(request, current, parsed, pages)` checks the request against
the current missing-field set and checks exact response keys, string/null values and
a 512-character per-value limit. It uses existing numeric/date/deadline/party validators
and normalization without rounding. Invalid fields are rejected individually; wrong
response keys refuse the entire answer. It checks role swaps and identical parties,
including already-found parties represented only by normalized data. Contract-number
substrings cannot become located evidence. Each accepted candidate retains the exact
model string separately and is marked `method=vlm`, `requires_review=True`.

Only independently extracted text/OCR on a supplied image page, with a matching span
box wholly inside that image region, can supply evidence. Scanned-only answers remain
unlocated; the image region itself never becomes an evidence box. Validation1.1.0
matches each crop independently using only complete, covered text spans. Hidden text
is masked on a copy, with original offsets preserved; outside labels cannot hide a
role swap or bind across separate crops. A repeated visible value can be located even
when its first page occurrence is outside the crop. Mask characters cannot become
source evidence: every evidence string is checked against the original text. Numeric
evidence additionally requires the complete original token and its original magnitude
word; dates and durations must match complete original grammar spans. Cropping cannot
turn part of a larger number, date or duration into located evidence. Location alone
does not prove that a number has the requested semantic role or is correct. The caller
must supply pages from the same original; this pure layer does not bind source hashes.
Invalid caller snapshots/requests raise validation errors; model-value failures return
structured reason codes. No raw response is persisted and no provider is invoked here.

`backend/tests/unit/test_local_vision.py` renders actual synthetic PDFs (including all four
page rotations and an oversized page) and intercepts HTTP with `httpx.MockTransport`.
It checks exact transmitted PNG bytes, bounds, no redirected/duplicate request, proxy
configuration, timeout/context failure classification, ledger output and privacy of errors.
Fake-clock streams cover cumulative trickle time, delayed headers/last chunk/EOF and
within-budget success without sleeping, opening a network socket or loading a model.
These are deterministic system/protocol tests, **not model measurements**.

`backend/tests/unit/test_vision_stage.py` covers the missing-field contract, stale requests,
schema bypass attempts, exact digits/range/scale and invalid-date checks, role swaps,
existing normalized parties, partial rejection, source-region boundaries and honest
unlocated evidence. These synthetic deterministic cases are not an untouched model holdout.

Next A07 work: reference immutable attempt artifacts during transactional publication; job integration
with opt-in configuration, source/generation checks under the publication guard and coverage/failure reporting. Only then run an
approved installed local vision model on synthetic cases and report measured results with the
exact model identity. A09 still needs its own PDF/OCR/VLM protocol and separately identified
inputs/runs; A10 still needs real comparisons, without placeholder metrics.


## Verified PDF snapshot preparation (2026-11-13)

`extraction.vision.source.prepare_vision_source(path, source, current, regions)` now
prepares up to two explicit regions from a single byte snapshot. `VisionSource`
contains project/document/generation UUIDs and the expected original SHA256. Source
reads are capped at25MiB; a mismatch is refused before native PDF parsing. Rendering
and independent text geometry both read the same private temporary PDF copy, which
is removed on success/failure. A replacement of the original path during preparation
cannot mix the rendered image with text from different bytes. Image-only pages
remain without located text evidence; no OCR/model is invoked by this helper.

`PreparedVision.binding_sha256` binds the full request (including exact image bytes),
source identity, renderer/source versions, text geometry and complete current field
snapshot. `validate_prepared_vision` requires the fresh source identity and fields,
and refuses changed inputs with `stale_source_binding`. Mutable nested Pydantic/page
objects are included in the digest; a frozen outer object alone is insufficient.
Private PDF/text/image content is excluded from the prepared object's repr.

This digest is an integrity check, not an authenticated signature or a transactional
publication fence. The job caller still must read/check the current database generation
under the publication guard and persist immutable raw output, model identity, request
provenance and accepted/rejected results atomically. None of those writes or product
job invocations are implemented by this helper. Native PDF CPU/RSS limits remain as
above. Tests in `test_vision_source.py` use synthetic PDFs, source replacement,
identity/generation changes, text/geometry/schema mutation, rotations, crop exclusion,
image-only pages, bounded reads and temporary-file cleanup; these are system checks,
not extraction/model accuracy results.


## Immutable attempt envelopes (2026-11-13)

`jobs.vision_artifacts.persist_vision_attempt(storage, attempt_id=..., prepared=...,
source=..., current=..., config=..., response=...)` saves one bounded JSON envelope
in the immutable `originals/vision_attempts/<project>/<document>/<attempt>.json`
namespace. It uses existing leased staging, capacity admission and atomic no-clobber
promotion. Files are owner-readable only (0400). No model/provider, DB, API or product
job is invoked. It returns the artifact key, SHA256, byte size and attempt UUID.
This namespace contains attempt evidence, not uploaded PDF originals.

The envelope retains the exact raw model string without truncation, full request
including image bytes, independent text geometry/current fields, source/generation
and binding hashes, protocol/render/prompt versions, explicit caller-recorded model
ID/version/config and response metadata. Model identity is recorded, not independently
certified. Do not supply credentials in model identifiers. The parsed provider cache
is retained for audit, but validation reparses raw text: duplicate object keys,
non-JSON constants and non-object roots cannot supply candidates. Unfinished model
responses cannot supply candidates. The validation snapshot and accepted/rejected
candidates are stored alongside the raw response; all candidates still require review.

The raw response limit is128KiB UTF-8 and complete envelope limit16MiB. Oversized
payloads are refused, never silently truncated. A stale source binding is refused
before staging. Every new attempt needs a new UUID; an existing key is never replaced,
even by a replay with identical content. A storage error returns no artifact reference.
Only the leased staging file is cleaned: a possibly promoted destination is retained
when write confirmation fails. Existing storage semantics apply; this is not an
atomic filesystem-plus-PostgreSQL transaction or proof against a host power loss.

`publication=unpublished_attempt` is deliberate. The next publication step must bind
the attempt/ledger identity, verify original and generation under the shared DB guard,
then append results and artifact reference transactionally. Storing an attempt alone
must never advance a current extraction run. Failure/oversize handling for invocation,
transactional publication, opt-in job invocation and actual approved local model
execution remain open. No model-quality or Path B result is established.

## Verified attempt reads (2026-11-13)

`read_vision_attempt(storage, artifact, prepared=..., source=..., current=...,
config=...)` reads exactly one bounded byte snapshot from the expected project/document/
attempt namespace. It checks the trusted reference's byte size and SHA256 before JSON
decoding, refuses duplicate keys/non-JSON constants and requires the complete supported
envelope with a timezone-aware timestamp. It matches the exact prepared request/images,
text geometry, current fields, source/generation, versions and invocation configuration.
The persisted validation is compared with validation freshly computed from raw output;
stored candidates and the provider's parsed cache cannot bypass it. Unknown envelope or
response fields are refused. Malformed private content is omitted from refusal messages.
Missing files/storage errors propagate and never fall back to cached candidates.

The artifact reference and expected configuration must come from trusted application
state, independently of the file. SHA256 is an integrity check, not authentication:
an attacker able to replace both the complete coherent envelope and its trusted reference
is outside this check. The reader requires the prepared snapshot supplied by the caller;
it does not reconstruct trusted source geometry from untrusted artifact JSON. It performs
no writes, provider calls or DB operations, and returns revalidated candidates still
requiring review. A subsequent DB publisher must verify the ledger reference and fence
fresh generation/source/field state through commit. The return value alone is never
permission to publish. Synthetic tampering tests are system-safety evidence, not measured
VLM extraction quality.

## Ledger identity admission (2026-11-13)

`jobs.vision_ledger.VisionAttemptLedger` implements the existing guard's local
`LedgerWriter` interface for exactly one invocation. It takes the same attempt UUID
as the immutable artifact, verified prepared/source/current inputs and an explicit
model configuration. It snapshots configuration and non-content provenance before
the call. The append-only `llm_call_ledger` row retains the document/generation,
original/request binding hashes and protocol versions in `config.vision_attempt`.
No research schema, ModelConfig, historical ledger rows or migrations change.

The writer checks local extraction purpose, project, configuration, attempt number
and absence of research identities. It commits the row in its own short transaction.
A mutex admits one record; a refused or uncertain write consumes the instance and
cannot be replayed through it. Reconstructed instances rely on the database primary
key to refuse duplicate UUIDs. This writer does not itself invoke a provider, prevent
a caller from making further network requests, retry calls or publish extraction.

`read_ledgered_vision_attempt` takes a trusted application Session and artifact
reference. It requires a matching successful local extraction ledger row before
reading/revalidating the artifact; failed, missing, hosted, unrelated, stale or
research attempts cannot supply candidates. This records invocation provenance,
not certified model identity or independent authentication of raw text. The artifact
hash/reference must still come from trusted application state. A future publication
transaction must store that reference and hold current source/generation/field fences
through commit. Opt-in job integration remains unimplemented.

The joined synthetic guard/artifact test also exposed and fixed a reader defect:
actual compatible responses carry `response_mode` and `schema_fallback_used` in an
`OpenAICompatResponse`. Reading them as the base response silently lost those fields
and then refused the otherwise intact envelope. The reader now reconstructs the
compatible response when those keys are present; exact full-envelope comparison
continues to reject unknown fields. Both supported response modes have regressions.

Unit verification uses intercepted HTTP and mocked Session transactions. The new
PostgreSQL durability/duplicate-identity integration test is collected but was not
executed while API readiness reports database/Redis/Qdrant unavailable. Neither
unit transaction mocks nor collection establish actual database durability, complete
transactional publication, product-job acceptance or VLM extraction accuracy.

## Joined one-shot invocation (2026-11-13)

`jobs.vision_attempt.LocalVisionAttempt` joins the existing prepared input, guarded
local invocation, independently committed ledger and immutable artifact storage.
Construction takes explicit source/current fields/config/endpoint/attempt UUID and
deep-copies all mutable nested inputs. It opens no HTTP client and invokes no model.
An explicit `execute()` sends only that captured request; no request or response can
be supplied at execution time. A mutex consumes the instance before client creation,
so concurrent/repeated execution cannot send another request. The owned HTTP pool is
closed after the call, including ledger failures, before artifact persistence.

The returned artifact is still an unpublished attempt, never an extraction result.
Invalid JSON is retained without candidates. HTTP, uncertain ledger, storage and
uncertain promotion failures never trigger an automatic retry. A successful ledger
can exist without a confirmed artifact; a possibly promoted artifact is retained.
Do not reconstruct a failed instance to repeat its model invocation.

Migration0020 adds permanent `vision_invocation_claim` admission. Before constructing
the client, `execute()` independently commits an INSERT with UUID conflict refusal.
An existing result-ledger UUID also refuses admission, covering pre-migration attempts.
Database errors or uncertain COMMIT stop before HTTP. Claims never expire, are never
automatically reclaimed and survive failed invocation/result persistence; they prove
admission, not actual execution or success. Independent executors sharing the database
can admit a given UUID only once. PostgreSQL runtime proof remains pending; unit tests
exercise actual file-SQLite uniqueness/transactions and intercepted HTTP, plus mocked
commit failures. Before product dispatch, add current source/generation/field publication
fences held through commit. The lower-level provider/writer APIs
remain trusted building blocks and do not enforce this joined lifetime themselves.
No job route or automatic invocation is enabled; actual model execution still needs
an approved local configuration and the one-resident-model resource policy.

Joined synthetic tests also reproduced an inherited privacy defect: malformed HTTP200
usage/content/finish/request-ID metadata could raise an exception containing private
input, which the budget guard copied into ledger errors. The vision adapter now converts
unexpected exceptions into a static infrastructure error before that guard; known safe
call-error classifications remain intact. Five pre-fix regressions failed and now pass.
Text-adapter behavior is unchanged. These tests intercept HTTP and mock transactions;
they establish neither actual database durability nor vision model quality.

The claim cannot fence trusted callers bypassing `LocalVisionAttempt` through the
lower-level provider, nor reuse of a different UUID for the same semantic request.
A historical result-ledger check is not a lock on simultaneous legacy writers.
Deploy migrations0020 and0021 before using the executor; they were generated offline, not applied
to the unavailable local database. No model or product job is enabled by this change.

## Trusted artifact reference registration (2026-11-13)

Migration0021 adds `vision_artifact_reference`: attempt UUID, project/document/generation,
original/input binding hashes, immutable storage key, SHA-256, byte size and timestamp.
Foreign keys require the permanent claim and result ledger; PostgreSQL triggers reject
UPDATE, DELETE and TRUNCATE. The reference is invocation evidence, not a published
document/extraction generation; its document/generation UUIDs are snapshots, deliberately
not foreign keys establishing product publication. The future publisher must check them
against current product state transactionally. No historical ledger/artifact is rewritten.

`LocalVisionAttempt.execute()` now registers its exact returned artifact after storage,
in a third independent transaction. Registration verifies the matching claim and local
ledger, reads the complete bounded artifact and revalidates its envelope and raw answer.
Invalid model answers are retained with references too, without candidates. Failed or
uncertain registration preserves immutable evidence and consumes the executor; it cannot
retry HTTP, upsert or replace a trusted hash. Register only from the internal executor;
never use user-supplied reference data or trust a hash read from the artifact itself.

`read_registered_vision_attempt(session, storage, attempt_id, ...)` loads key/hash/size
from trusted database state and requires exact source/generation/binding plus a successful
local ledger before revalidation. Missing, stale, corrupt or failed evidence cannot yield
candidates. Reads perform no writes or model calls. This still needs fresh source/fields
and publication fences held through commit; it does not itself obtain or hold those locks.

Synthetic unit tests intercept HTTP and use mocked database state plus actual file-SQLite
reference insertion, uniqueness and rollback. PostgreSQL joined-execution/immutability
tests are collected only while the database is unavailable. No actual model execution,
quality metric, migration application or product acceptance is claimed.

## Crop-validation compatibility — 2026-11-13

New attempt envelopes use `vision-attempt-1.1.0` and explicitly record
`validation_version=vision-validation-1.1.0`. The strict reader refuses older or
unknown validation envelopes; immutable stored attempts are never rewritten or
automatically retried. Current generation publication and actual model execution
remain open A07 requirements. The crop regressions are synthetic guard tests,
not vision-model quality measurements.


## Role validation across supplied images — 2026-11-13

New envelopes record `validation_version=vision-validation-1.1.1`; the envelope
layout remains `vision-attempt-1.1.0`. The reader refuses the previous validation
version without rewriting stored artifacts or replaying model calls.

Party-role checks consider mentions from every supplied image, independently
within each crop. An unlabelled first occurrence can no longer hide an opposite
role label attached to the same organisation in a later crop or page. Previously,
passing the first located span restricted the role check to that one crop/page,
so reversing image order could change rejection into acceptance. Hidden page
content remains excluded, and a label cannot bind across separate crops.
Located evidence still comes from one actual visible text occurrence; all
candidates require review. These are synthetic validation regressions, not
measured vision-model accuracy or completed product-job publication.

## Complete visible identifier evidence — 2026-11-13

New envelopes record `validation_version=vision-validation-1.1.2`; the envelope
layout remains `vision-attempt-1.1.0`. Older validation versions are refused
without rewriting immutable attempts or replaying model calls.

Contract-number location searches beyond substring matches to find a complete
visible occurrence. For example, `SYN-999` before `SYN-99` no longer hides the
second occurrence. Identifier components joined by a dot are not independent
numbers; sentence-final punctuation remains allowed. Matching preserves the
existing case/quote/whitespace folding, original character offsets and exact
printed evidence. Image order cannot make a substring displace a complete hit.

Evidence additionally requires every non-whitespace character to belong to a
visible independent text segment. Comparing with original text alone is
insufficient: the masking character `X` can itself occur in source identifiers,
currency codes or party names. Partial geometry cannot certify hidden matching
characters. Party-role binding applies the same coverage predicate to the whole
label-to-organisation context, preventing masked names from inventing an
opposite-role association. The shared text-LLM guard retains its default behavior;
the additional context predicate is explicitly supplied by vision validation.

Candidates without independent evidence retain the exact model string and require
review. These are synthetic deterministic regressions, not measured model quality,
transactional publication or completed product-job integration.

## Current-state admission transaction — 2026-11-13

`jobs.vision_publication.guard_current_vision_attempt` adds admission for a future
post-extraction publisher. It owns a fresh PostgreSQL READ COMMITTED transaction
and keeps the shared project-input advisory lock through the caller's body and
transaction completion. Other isolation modes are refused: a REPEATABLE READ
snapshot established while waiting for the advisory lock could miss a preceding
publication. The helper itself writes no extraction, evidence or review rows.

It freshly checks project/archive state, contract/document identity and hash,
latest generation (timestamp plus UUID tie-break), terminal successful/partial
run, no active processing, and the persisted supported-field set, types, raw and
normalized values, method, flags and rule identity. A missing DB row never means
`not_found`: that status requires `not_applicable` evidence and all NULL values.
Any historical review of a supported field refuses admission, including rejection;
explicit reviewed-state handling remains an integration requirement. Existing found
`llm/vlm` predictions cannot be represented by the current rule/OCR input DTO and
therefore conservatively refuse; this must be resolved before post-LLM job wiring.

Project NO KEY UPDATE fences archive/settings updates while remaining compatible
with validation's earlier project-FK KEY SHARE lock. Project FOR UPDATE would
deadlock when validation then waits for the input advisory lock. Document FOR UPDATE
also fences the FK insertion of a newly started job, which does not use the input
advisory lock. These SQL modes have compilation regressions; actual PostgreSQL
interleaving is specified in `tests/integration/test_vision_publication.py` and
still requires execution after database availability returns.

The original is read with the same 25MiB cap and checked against both persisted
size and hash before the DB-registered artifact is read and its ledger, binding
and raw-answer validation rechecked. Storage errors refuse admission. Originals
remain immutable by storage policy; this is not protection against an independent
filesystem writer changing bytes after verification. Callers must not commit or
roll back inside the guard, invoke a model inside it, or cache its candidates for
later publication outside the transaction. Failed body/COMMIT errors propagate
without automatic replay. This adds no job dispatch, accepted prediction writes,
publication receipt, model invocation or model-quality measurement. Those remain
separate unfinished A07 requirements.

## Persisted evidence freshness — 2026-11-13

Current-state admission now refreshes supported-field evidence and its page through
explicit eager loading with `populate_existing`. Value equality alone is insufficient:
located predictions require exactly one matching evidence row, belonging to the current
document, with the same page number, source, text span and character offsets. Bounding
boxes and page dimensions must equal the prepared snapshot at PostgreSQL NUMERIC(10,2)
precision (ties away from zero); original geometry is never rewritten. Missing or
unlocated predictions must have no persisted evidence and their exact corresponding
status. Unexpected evidence cannot be hidden behind `not_applicable` or `unlocated`.

A synthetic regression reproduced unexpected evidence escaping the previous admission
check before storage I/O. Tests also cover changed location/text/provenance and correct
stored rounding. They do not prove PostgreSQL transaction behavior or model accuracy.
No artifact/validation format changed, no immutable attempt was rewritten, and accepted
publication, receipts and job integration remain unfinished.

## Durable historical candidate admission — 2026-11-13

`jobs.vision_acceptance.accept_vision_candidates` now records a one-time historical
admission receipt in migration0022's `vision_candidate_acceptance`. This is **not**
human approval or publication into product fields. It obtains the existing current-state
guard, revalidates registered immutable evidence and writes the receipt in that same
transaction under the shared project-input lock. The returned frozen receipt is exposed
only after COMMIT succeeds. A joint deep copy of prepared source/current/config inputs
prevents subsequent caller mutations from changing receipt construction.

Admission requires at least one unique supported candidate, explicitly missing in the
current snapshot, with matching type, `method=vlm` and `requires_review=True`. The receipt
contains attempt/project/document/generation IDs, source and binding hashes, validation
version and ordered accepted field names only. Exact values, raw answers and evidence
remain in the original immutable artifact. Rejected fields are never included. The
attempt has a foreign key to its trusted registered reference and a primary key preventing
duplicate admission; PostgreSQL triggers refuse UPDATE, DELETE and TRUNCATE.

`read_vision_acceptance` reads only historical metadata for an exact attempt and
project/document scope, including after a lost COMMIT acknowledgement. It does not check
current freshness, return candidates, retry writes or call a model. A missing result is
not proof that an uncertain concurrent transaction cannot later commit. Future owning-job
publication must reacquire and rerun all source/generation/review/field checks; the receipt
is not permission to publish stale candidates.

No detached `ExtractionRun` is created: analyzer/validation/assistant currently select
`ProcessingJob.current_run_id`, while annotation/retrieval use the latest extraction run.
Creating a new independent generation here would give those consumers different current
predictions. Owning-job integration, reviewed/post-LLM handling and consistent generation
publication remain unfinished A07 work. No endpoint or model dispatch was enabled.

Synthetic tests exercise actual SQLite insert/rollback/uniqueness and a successfully
committed write with lost acknowledgement, followed by metadata recovery. These do not
prove PostgreSQL locks/FKs/triggers or model quality. PostgreSQL tests are provided but
still await runtime availability; migration0022 has not been applied to the local stack.

## Bound owning-job admission (2026-11-13)

`VisionSource` can now carry paired `owner_job_id` / `owner_attempt_id` UUIDs.
Both or neither are required. They enter the exact source/request binding,
immutable attempt envelope and ledger provenance. `vision-source-1.1.0` explicitly
refuses prior source bindings; existing envelopes are never upgraded or replayed.
An unbound source still requires no active processing job.

For a bound source, `guard_current_vision_attempt` acquires the shared project
input lock, then the owning job and its latest numbered attempt with fresh reads
and row locks. Admission requires a document-scoped PROCESSING reprocess job for
the exact document, no cancellation request and no result pointer of its own.
Its exact latest attempt must be running with a non-expired timezone-aware lease.
Other active jobs still refuse. Source hash, published generation, stored fields,
review refusal and trusted artifact/ledger checks continue to apply. Locks remain
held through the caller's transaction body and commit/rollback. Acquisition follows
the existing job-before-attempt order used by cancellation and the sweeper.

This helper admits candidates under an identified worker; it does not dispatch
VLM work, change the allowed public processing methods, grant a model opt-in or
publish fields. Historical candidate receipts remain historical metadata. Atomic
append-only result publication with a job pointer, explicit reviewed-state
handling and approved model execution remain open A07 work. The current
PostgreSQL cancellation/supersession tests are collected but not executed while
the database is unavailable. Synthetic unit and SQLite query-selection checks
are separate from PostgreSQL locking proof and vision-model quality.
