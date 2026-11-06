# Full written project scope — owner expanded 2026-11-06

This plan supersedes the earlier MVP-only completion boundary. The owner requested all written
project tasks and improvements. Must/Should/Later features are included below; explicitly Out
items in PRD remain excluded. Existing approvals remain real: no model downloads >1GB, heavy
Paddle installation, hosted/private-document calls, research freeze or final spend without the
specified approval/data. Code, synthetic diagnostics and actual human evidence are separate.
Do not invent gold, reviewers, official checklists, model results or production acceptance.

## Finite implementation queue

| ID | Requirement/source | Current state | Acceptance / dependency |
|---|---|---|---|
| A01 | BP04 correction→revalidation | Implemented 2026-11-06, integration pending | saved review survives validation failure; no extra runs for approval/reject/replay; actual API/UI proof |
| A02 | BP07 persistent chat | Implementing (chat_qa), migration0011 | project-scoped immutable messages/public answers/citations/trace; restore after reload; bounded history; no models on GET; preserve abort/project switch |
| A03 | BP01/02/03/04 audit events | Implementing (readiness_review), migration0012 | atomic append-only event ledger; privacy-safe classifications/IDs; refusal semantics; project-scoped bounded API |
| A04 | F22 / BP11 package completeness | Implementing (api_error_qa), migration0013 | versioned user-defined checklist, classification-only without template, exact missing items, unknown/not-checked honest; snapshot/evidence; append-only decisions; API/RU-KK UI |
| A05 | BP01 archive + project settings | Pending after A03/A04 | archive/restore API and UI without deleting originals/history; explicit visibility filters; language preference distinct from detected language; audit events |
| A06 | F18 reproducible synthetic demo | Existing UI E2E and research smoke pieces, unified scripted demo pending | fresh isolated synthetic project + pipeline/review/validation/research pilot/export, no manual DB edits, no freeze/network models/hosted spend; honest mock quality |
| A07 | F14 VLM unresolved-field fallback | Not implemented | versioned image/region request/provider, same ledger/guards, source evidence, resource limits; local diagnostic first; actual model choice/download approval required |
| A08 | OCR benchmark Paddle comparison | Tesseract implemented; Paddle adapter/comparison pending | optional engine adapter, same synthetic evaluation set/CER/fields/time/RSS; no invented measurements; heavy install needs approval |
| A09 | F20 true Path B execution | Not implemented; path=B flag alone is insufficient | dedicated PDF→OCR/VLM protocol/inputs, preprocessing version/stage persistence; no Path-A aggregate/data mixing; cannot label text-only execution Path B |
| A10 | F21 Model Lab | Pending A07–A09 | real method/run comparisons and measured results UI; disabled/absent backends explicit; no placeholder metrics |
| A11 | F23 presence detection | Not implemented | bounded OpenCV candidate detection, bbox, uncertainty/not-checked; human confirm/dismiss; no authenticity claims; annotated scans required for quality proof |
| A12 | F24 users/roles/project ACL | Not implemented | account/session lifecycle, project membership/roles, all source/document/job/review/research routes fenced; owner chooses actual credentials; localhost remains default |
| A13 | Operational written follow-ups | Partial | safe retention only after explicit policy; integrity audit, optional monitoring/telemetry, rate/research quotas, CI target coverage; prioritize concrete requirements, not architecture wish-list |
| A14 | F10/F19 research deliverable | Code present, real evidence incomplete | reusable real data, named blind annotators/adjudicator, method approval/preregistration, two540-call final runs within approved budget and actual report |
| A15 | Lost historical originals |4exact recovered;21missing | exact matching backup/source bytes; hashes/sizes in var/original-recovery-after.json; never fabricate/recreate different bytes/delete evidence |
| A16 | Production/remote CI acceptance | Local tests/restore verified; target pending | authorized target server/environment and GitHub run evidence; no push/commit currently authorized |

## Coordination and verification

- Root integrates models registration, API router imports, migration chain and final checks.
- Reserved revisions:0011chat history →0012audit →0013package. Additional migrations assigned
  sequentially by root; do not create competing heads or edit historical applied revisions.
- Preserve all pre-existing dirty changes and immutable originals/raw outputs/frozen configs.
- Current existing primary app was found stopped on2026-11-06; root restarted intended3100/8001
  and combined local worker using verified .next-completion. Docker DB/Redis/Qdrant are running.
  Running processes currently still use the previous release until new migrations/source pass.
- Run focused tests during implementation; after each integrated stable batch run relevant
  source/type/migration/unit/integration/browser gates once. Do not repeat green suites unchanged.
- Source specs contain historical status statements. Update them using evidence; do not mistake
  stale prose for either proof of completion or a newly missing feature.

## Not tasks to implement

Legal/engineering/permitting verdicts, signature/seal authenticity, fraud accusations, government
portal integration, LLM arithmetic, automated cost estimating, model training/fine-tuning and
private/real documents or model weights in git are explicitly out of scope (PRD5.2).
vLLM/Ray/S3/MinIO suggestions are scaling options without a selected requirement, not automatic
new implementation obligations.
