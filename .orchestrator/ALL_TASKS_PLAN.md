# Full written project scope — owner expanded 2026-11-06

This plan supersedes the earlier MVP-only completion boundary. The owner requested all written
project tasks and improvements. Must/Should/Later features are included below; explicitly Out
items in PRD remain excluded. Existing approvals remain real: no model downloads >1GB, heavy
Paddle installation, hosted/private-document calls, research freeze or final spend without the
specified approval/data. Code, synthetic diagnostics and actual human evidence are separate.
Do not invent gold, reviewers, official checklists, model results or production acceptance.

## Source reconciliation — 2026-11-13

The state column below was reconciled against current source and tests. "Implemented"
is a source capability, not a fresh test pass, deployment acceptance or quality result.
Historical dated results remain in CURRENT_CHECKPOINT.md and their reports. The current
API8001 readiness probe returned503 (database/Redis/Qdrant unavailable, storage ok);
new API acceptance is pending service availability. Do not rerun the completed101-PDF
collection or alter its immutable snapshots to close this gate.

Next verification: restore availability of the existing stack after the owner's manual
Docker pause, then coordinate promotion of the latest verified client and run ordinary
runtime/mobile/PDF acceptance. Do not start another supervisor or overwrite a live build.
This does not make the rest of the queue human-blocked: A07–A10 and A12 still require
implementation; model/dependency approvals gate their actual evaluated execution.

## Finite implementation queue

| ID | Requirement/source | Current state | Acceptance / dependency |
|---|---|---|---|
| A01 | BP04 correction→revalidation | Implemented; fresh runtime acceptance open (`backend/tests/integration/test_manual_review_revalidation.py` covers refusal/revalidation failures) | saved review survives validation failure; no extra runs for approval/reject/replay; actual API/UI proof |
| A02 | BP07 persistent chat | Implemented (`backend/src/qurylys/api/v1/chat.py`, migration0011; `test_chat_history.py`) | project-scoped immutable messages/public answers/citations/trace; restore after reload; bounded history; no models on GET; preserve abort/project switch |
| A03 | BP01/02/03/04 audit events | Implemented (`backend/src/qurylys/api/v1/audit.py`, migration0012; `test_audit_ledger.py`) | atomic append-only event ledger; privacy-safe classifications/IDs; refusal semantics; project-scoped bounded API |
| A04 | F22 / BP11 package completeness | Implemented (`backend/src/qurylys/api/v1/packages.py`, migration0013; `test_packages_api.py`) | versioned user-defined checklist, classification-only without template, exact missing items, unknown/not-checked honest; snapshot/evidence; append-only decisions; API/RU-KK UI |
| A05 | BP01 archive + project settings | Implemented (`backend/src/qurylys/api/v1/projects.py`; `test_project_management.py`, web `project-management.test.ts`) | archive/restore API and UI without deleting originals/history; explicit visibility filters; language preference distinct from detected language; audit events |
| A06 | F18 reproducible synthetic demo | Implemented script; fresh full-stack rerun pending ([procedure](../docs/SYNTHETIC_DEMO.md), `backend/scripts/demo.py`; `test_demo.py`, `test_demo_research.py`) | fresh isolated synthetic project + pipeline/review/validation/research pilot/export, no manual DB edits, no freeze/network models/hosted spend; honest mock quality |
| A07 | F14 VLM unresolved-field fallback | Partial: renderer/local adapter, missing-field guards, source binding, immutable attempts/reads, joined ledger invocation, permanent UUID admission, trusted references, current-state admission transaction, durable historical candidate receipts, persisted post-LLM input snapshots and bound owning-job admission implemented (PostgreSQL runtime proof pending) ([protocol](../docs/LOCAL_VISION_PROTOCOL.md)); accepted-field publication and job wiring pending | receipts are metadata-only historical admission, not human approval/product publication; current-run readers now share published job-pointer selection; owning-job integration must still recheck freshness; explicit reviewed-state and post-LLM job dispatch integration, atomic accepted-field/job-pointer publication, actual model choice/download approval and synthetic diagnostic remain open; no model-quality claim |
| A08 | OCR benchmark Paddle comparison | Tesseract implemented; optional local Paddle3 benchmark adapter + fixed-input harness implemented (`backend/scripts/compare_ocr.py`); actual Paddle execution/comparison pending | optional engine adapter, same synthetic evaluation set/CER/fields/time/RSS; no invented measurements; heavy install needs approval |
| A09 | F20 true Path B execution | Not implemented; path=B flag alone is insufficient | dedicated PDF→OCR/VLM protocol/inputs, preprocessing version/stage persistence; no Path-A aggregate/data mixing; cannot label text-only execution Path B |
| A10 | F21 Model Lab | Pending A07–A09 | real method/run comparisons and measured results UI; disabled/absent backends explicit; no placeholder metrics |
| A11 | F23 presence detection | Experimental bounded detector and package wiring implemented, default off (`backend/src/qurylys/packages/presence.py`; `test_presence_candidates.py`, `test_packages_api.py`); quality acceptance open | bounded OpenCV candidate detection, bbox, uncertainty/not-checked; human confirm/dismiss; no authenticity claims; annotated scans required for quality proof |
| A12 | F24 users/roles/project ACL | Not implemented | account/session lifecycle, project membership/roles, all source/document/job/review/research routes fenced; owner chooses actual credentials; localhost remains default |
| A13 | Operational written follow-ups | Partial; see [finite readiness dispositions](REMAINING_READINESS.md), not historical review proposals | safe retention only after explicit policy; integrity audit, optional monitoring/telemetry, rate/research quotas, CI target coverage; prioritize concrete requirements, not architecture wish-list |
| A14 | F10/F19 research deliverable | Code present, real evidence incomplete | reusable real data, named blind annotators/adjudicator, method approval/preregistration, two540-call final runs within approved budget and actual report |
| A15 | Lost historical originals |4exact recovered;21missing | exact matching backup/source bytes; hashes/sizes in var/original-recovery-after.json; never fabricate/recreate different bytes/delete evidence |
| A16 | Production/remote CI acceptance | Local tests/restore verified; target pending | authorized target server/environment and GitHub run evidence; no push/commit currently authorized |

## Coordination and verification

The service snapshot below is historical (2026-11-06); it is not current liveness
evidence. See the reconciliation above and the latest checkpoint before acting.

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
