# Independent supervisor review and read-only storage audit

Root performed no implementation edits while background CLI67286 owned implementation. Reviewer /root/readiness_review read only .orchestrator/codex_supervisor.py and tests. Normal same-thread retry18000s, model fallback, inherited flock and no quiet watchdog verified in source;7 subprocess tests pass. Two remaining robustness bugs must be fixed before claiming crash-safe automatic continuation:

1. model_index persists without model chain identity. Changing CODEX_MODEL or CODEX_FALLBACK_MODELS can reinterpret old index after dedupe and choose wrong model. Persist chain fingerprint/reset on change, or active model name. Add restart test with changed preferred chain.
2. thread.started and limit events are parsed only AFTER child terminates. If supervisor is SIGKILLed and child later terminates on a usage limit, next supervisor (after child releases inherited flock) has no saved ID/deadline and starts new thread immediately. Persist events live OR record attempt log offset before spawn, and after acquiring lock recover incomplete attempt from that log. Preserve exact thread and five-hour wait from actual limit. Add real subprocess parent-kill + delayed child-limit + restart regression; no model/network needed. Do not terminate a live actual CLI for testing; synthetic harness only.

Root read-only local storage audit:83document rows,25 original paths missing. Exact SHA256 AND size matches found for4 missing rows against current datasets/synthetic:
-01a1a1f1-76dd-7727-8dc5-0835a6ea4938 contract_ru.pdf
-01a1a1ee-f225-7003-ba12-3a0a01ee4de4 contract_ru.pdf
-01a1a58d-b6df-7288-8d3c-20232ba41e4b contract_kk.pdf
-01a1a58d-b333-7440-832f-74418f73ef87 contract_ru.pdf
No matching bytes for remaining21 among synthetic canonical PDFs and58 present originals. Nothing restored yet; no DB changes. Restore only exactly matching bytes to ABSENT destination through safe staging/immutable promotion or atomic no-clobber link, never overwrite existing data. Other21 require evidence/source, cannot fabricate. Do not auto-delete records.

Plugin confirmed ecc@ecc enabled, installed /Users/a1/.claude/plugins/cache/ecc/ecc/2.2.3, project roles in .claude/agents. Root read verification-loop/SKILL.md and hooks config; use relevant verification workflow, do not pretend Claude hooks are automatically running under Codex. No plugin scripts executed, no secrets inspected.

Additional read-only integrity audit: all58 present original files match BOTH database SHA256 and size_bytes;0 corrupt/mismatched bytes found.25 remain missing. No DB or storage writes performed.

## Follow-up independent validation review (after double snapshot patch)
Material remaining race: backend/src/qurylys/validation/service.py second snapshot check precedes _persist and commit. Another writer may append FieldReview or finish a new extraction in that interval. Run still becomes completed, and _persist may auto-resolve old findings from stale inputs. Current test_validation_freshness changes only inside evaluate and misses this window. The new manifest correctly identifies historical inputs and catches mutations during evaluation, but does not fully meet freshness acceptance. Fix with a guard shared by all input writers through publication, OR compare saved manifest on result reads and explicitly expose/show stale state. Do not claim historical results never age. Add deterministic mutation after second check/before persist or guarded writer test. Preserve truthful historical identity. Reviewer performed no edits/tests.
