# Data Management Plan

Basis: Assignment 7 ethics section; `docs/RESEARCH_DESIGN.md` sections 4.2 and 17; `docs/RUN_READINESS.md`. The main risks are accidental disclosure and reviewer identification.

## 1. Principles
- Use only documents whose access and reuse terms permit research.
- Public availability alone is not treated as permission to redistribute content.
- Raw uploads and raw model outputs are immutable; corrections are append-only.
- No real or private document text, secrets or model weights in git. Only manifests and hashes.

## 2. Data inventory

| Data | Contains | Identifiable? | Location | Fate |
|---|---|---|---|---|
| Source PDFs (candidate pool) | original public procurement documents | may contain personal and commercial data | `var/` (gitignored) inside encrypted storage: [encrypted storage location] | deleted with other identifiable working data within six months of assessment |
| Pool manifest | URL, date obtained, reuse terms, SHA-256 | no | manifest only | kept if it contains no restricted content |
| Sanitized excerpts | text after replacement of personal and confidential data | no, if sanitization is verified | `var/` | shared only if reuse terms permit |
| Reviewer records | consent form, language and experience, name for credit (optional) | yes | [encrypted storage location] | deleted within six months of assessment |
| Reviewer labels | labels under reviewer code | pseudonymous | database, `var/` | anonymized, then retained if permitted |
| Identity key | link between reviewer code and person (and between pseudonymized and source values) | yes | separate store: [separate key storage location] | deleted within six months of assessment |
| Model outputs, ledger | raw outputs, cost, hashes | no (sanitized input) | `var/` | aggregate results retained |
| Code, configs, frozen hashes | | no | git | retained |

## 3. Storage and access
- Working files are in encrypted, access-controlled storage: [encryption method], [who has access].
- The identity key is stored separately from the data under its own access control. It is never placed in git or in the same folder as the labels.
- `var/` is gitignored. Before every commit, check that no real document or form is staged.

## 4. Rights check (blocking step)
1. For each candidate document record source, date obtained and reuse terms.
2. Decide: terms permit research use, or permission granted (see `RIGHTS_REQUEST_TEMPLATE.md`), or exclude. Unclear or prohibiting terms mean exclusion.
3. Separate research use from redistribution: sharing excerpts requires terms that allow it.
4. Documents whose target values are confidential under their terms are excluded, not anonymized.

Current status (from `docs/RUN_READINESS.md`): all 101 pool documents have reuse terms "not stated". None can be used until this is resolved per document. Selection of the 35 documents, anonymization and any hosted call depend on this step.

## 5. Sanitization before any API submission
- Personal names, signatures, contact details and confidential commercial information are removed or consistently replaced across all paired versions (all six conditions).
- Field target values (numbers, dates, amounts) are not altered after gold labelling begins.
- A human checks the sanitized text; the checker and date are recorded per item.

## 6. Provider retention check (blocking step)
- Before the first hosted call, check the provider's data-retention and model-training terms.
- Use sanitized text only under acceptable research conditions; record the settings and the date in the config.
- If terms are not acceptable, do not call the provider. Hosted calls also need owner approval.

## 7. Reviewers
- Provide the information sheet and obtain signed consent before any task (`REVIEWER_CONSENT_FORM.md`).
- Reviewers see sanitized excerpts only and no personal data.
- Withdrawal is possible until the reviewer's contributions are anonymized and the dataset is frozen. Withdrawn labels are removed from the working data.
- Collect only what the study needs; name for credit only with agreement.

## 8. Retention and deletion
- Identifiable working data and the identity key: delete within six months of assessment. Record the date and who performed the deletion: [deletion date].
- Retain only permitted anonymized materials, code and aggregate results.

## 9. Sharing
- Shared: code, aggregate results, and anonymized materials only if the reuse terms permit.
- Otherwise publish only hashes and procedures.

## 10. Incident handling
Incidents: accidental disclosure (real document or form committed or sent, unsanitized text sent to a provider), reviewer identification, key and data stored together, loss of storage.
1. Stop the work involved (no further hosted calls, no pushes).
2. Contain: remove the item from the location, revoke access, rotate any exposed secret. If it reached a remote repository or provider, request deletion from them.
3. Record what, when, how and who was affected, in an incident log: [incident log location].
4. Tell affected reviewers and the supervisor: [supervisor contact]. Notify the document owner if their terms require it.
5. Fix the cause (checks, ignore rules, process) and note it in the log.
