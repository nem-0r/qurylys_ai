# Security follow-ups that need a schema change (no migration was created)

1. **Cross-process hosted budget reservation (#5).** The in-process registry covers all guards in
   one process. API and Celery worker are separate processes: add a `llm_budget_reservation`
   table (id, created_at, amount_usd, released_at, expires_at) or a `reserved` outcome in
   `llm_call_ledger`; reserve with `SELECT pg_advisory_xact_lock(<budget key>)` + sum(spend +
   open reservations) in one transaction before sending, release/convert on completion, expire
   stale rows (crash safety).
2. **Per-project access control (#1).** `project_member(project_id, principal, role)` and
   `api_token(id, hash, principal, created_at, revoked_at)`; every router resolves
   document/job -> project and checks membership.
3. **Idempotency cleanup.** `idempotency_record` is never purged: add an index on `created_at`
   and a periodic delete (TTL 24-72 h).
4. **Sweeper/quota queries.** Partial index `processing_job(status) WHERE status IN
   ('QUEUED','PROCESSING','RETRYING')` (used by the sweeper and the `max_active_jobs` quota) and
   `job_attempt(job_id, attempt_no DESC)`.
5. **Storage quota accounting.** Quota is computed with `sum(document.size_bytes)` per project;
   a global counter table would avoid the scan on large installs.
6. **Processed vs. real page count (#20).** `document.page_count` now keeps the real count; a
   separate `processed_page_count` column would let the UI show truncation (today: count of
   `document_page` rows).
