codex
Reviewed snapshot `45052c9`. No files modified; 213 selected unit tests passed. Database race and trigger scenarios were checked statically.

1. **Blocking — valid BoQ gold crashes freeze.** [research/dataset.py:547](/Users/a1/qurylys_ai/backend/src/qurylys/research/dataset.py:547)  
   One sample containing invariant labels (`condition=None`) and condition-specific descriptions (`condition="RU_STANDARD"`) → `sorted()` compares `None` with `str` → `TypeError`. Reproduced.  
   **Fix:** Sort using an explicit, null-safe key while preserving nulls in the serialized manifest.

2. **Blocking — stale workers can finish another worker’s claim.** [research/runner.py:143](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:143), [research/experiments.py:269](/Users/a1/qurylys_ai/backend/src/qurylys/research/experiments.py:269)  
   A sends a request; resume resets its call; B claims it; A returns → A’s finish matches B’s `started` row and makes A’s response terminal. B’s response is lost; both requests execute.  
   **Fix:** Give each claim a unique fencing token and require it in every attempt, finish, and release update.

3. **Blocking — freeze does not verify executable code.** [research/freeze.py:197](/Users/a1/qurylys_ai/backend/src/qurylys/research/freeze.py:197), [evaluation/normalize.py:172](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/normalize.py:172), [evaluation/scoring.py:61](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/scoring.py:61)  
   Change normalization/scoring logic → helper hashes can remain unchanged because they hash tables/versions, while `verify_frozen()` simply reuses stored hashes → changed scoring passes verification.  
   **Fix:** Hash actual source files and lexicons, record the commit, and recompute those hashes during verification.

4. **Blocking — freeze accepts incomplete or unresolved gold.** [research/dataset.py:471](/Users/a1/qurylys_ai/backend/src/qurylys/research/dataset.py:471)  
   Supply only agreeing A/B `contract_number` labels for every contract, or conflicting A/B values without adjudication → validation passes. Missing fields can disappear from analysis; unresolved gold becomes unscorable after freeze blocks corrections.  
   **Fix:** Validate the complete expected unit matrix and require every unit to resolve before freezing.

5. **Blocking — schema-invalid values can score correct.** [evaluation/scoring.py:104](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/scoring.py:104)  
   Gold date `2025-03-15`; output `{"contract_date":["2025-03-15"]}` → array is stringified, its date extracted, and the field scores correct. Reproduced; schema violation should invalidate every unit.  
   **Fix:** Validate against the frozen output schema before normalization, both during execution and rescoring.

6. **Blocking — actual invocation parameters need not match freeze.** [research/runner.py:355](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:355)  
   Freeze temperature `0`, JSON mode, and a retry policy; pass the same provider/model ID with temperature `0.7`, strict decoding, or different retry settings → runner accepts it.  
   **Fix:** Construct invocation settings from the frozen config and validate all effective parameters before execution.

7. **Blocking — Celery ignores recorded model seeds.** [research/tasks.py:42](/Users/a1/qurylys_ai/backend/src/qurylys/research/tasks.py:42), [research/runner.py:183](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:183)  
   Planned repetitions store `s`, `s+1`, `s+2`; `run_batch()` supplies no `provider_for_seed` → all calls use the factory provider’s unchanged seed, potentially `None`.  
   **Fix:** Make per-call seed application mandatory and pass a seed-aware provider factory through Celery.

8. **Blocking — crash recovery loses billed attempts and can resample model failures.** [research/runner.py:204](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:204), [research/runner.py:243](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:243)  
   Kill after provider completion but before ledger write → billed attempt disappears. Kill after recording `model_failure` but before `_finish()` → resume requests another output, potentially replacing invalid JSON with success.  
   **Fix:** Persist a pre-call reservation and atomically commit the raw attempt result with terminal finalization; recover durable results without another request.

9. **Should-fix — gold hash omits scoring-relevant inputs.** [research/dataset.py:529](/Users/a1/qurylys_ai/backend/src/qurylys/research/dataset.py:529)  
   Change accepted party forms or BoQ row order before freeze → accuracy or order-based matching changes, but `gold_sha256` does not. Label chronology/supersession also affects resolution without entering this hash.  
   **Fix:** Hash resolved values, accepted forms, exclusions, and ordered gold-line definitions.

10. **Should-fix — dataset hashing trusts stale text hashes.** [research/dataset.py:523](/Users/a1/qurylys_ai/backend/src/qurylys/research/dataset.py:523)  
    Edit `SampleVariant.text` before freeze without updating `text_sha256` → freeze records the old digest while the runner renders the new text.  
    **Fix:** Recompute hashes from stored text bytes during validation, freeze, and verification.

11. **Should-fix — normalization erases deadline semantics.** [evaluation/normalize.py:273](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/normalize.py:273)  
    `"30–90 календарных дней"` → `DUR:90:D:calendar`; `"90 дней после 15.03.2025"` → `DATE:2025-03-15`. Both can incorrectly match scalar gold. Reproduced.  
    **Fix:** Parse permitted complete value forms and reject ranges or date-plus-duration expressions rather than extracting one candidate.

12. **Should-fix — JSON floats hide numeric errors.** [evaluation/scoring.py:104](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/scoring.py:104)  
    Gold `1160000`; prediction literal `1160000.00000000001` → Python float `1160000.0` → correct score. Reproduced, contrary to the no-rounding rule.  
    **Fix:** Parse numeric literals with `parse_float=Decimal` throughout ingestion and rescoring.

13. **Should-fix — accepted party-name cores are compared with whole canonical parties.** [evaluation/models.py:85](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/models.py:85)  
    Gold `LLP|курылыс`, accepted core `құрылыс` as specified by DATA_MODEL; prediction `ТОО Құрылыс` → `LLP|құрылыс` → incorrectly rejected. Reproduced.  
    **Fix:** Compare legal-form codes separately and compare the predicted core against accepted cores.

14. **Should-fix — a permitted exclusion can stop the entire analysis.** [evaluation/aggregate.py:228](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/aggregate.py:228)  
    Exclude the sole `customer` unit of one contract across all conditions → scorer emits no customer rows → aggregation raises `ValueError: no units for field customer`.  
    **Fix:** Define and freeze the zero-eligible-unit policy, then implement consistent masks across all six conditions.

15. **Should-fix — ALL silently accepts missing repetitions.** [evaluation/aggregate.py:220](/Users/a1/qurylys_ai/backend/src/qurylys/evaluation/aggregate.py:220)  
    Repetition scores should be `(1,1,0)`; omit the third repetition’s primary-field rows → ALL averages two repetitions and reports `1` instead of `2/3`. Only an entirely absent condition is rejected.  
    **Fix:** Validate primary score coverage against the planned calls and expected gold units before aggregation.

16. **Should-fix — unchecked invariants pass freeze.** [research/dataset.py:455](/Users/a1/qurylys_ai/backend/src/qurylys/research/dataset.py:455)  
    Give a verified variant changed digits and `invariants_passed=None` → validation accepts it because only explicit `False` fails → the paired manipulation can change target values.  
    **Fix:** Require `invariants_passed is True` and validate the prescribed invariants against actual texts.

17. **Should-fix — agreement thresholds are never enforced.** [research/dataset.py:471](/Users/a1/qurylys_ai/backend/src/qurylys/research/dataset.py:471)  
    A/B agree on 2/15 values; adjudicate the other 13 → dataset can freeze despite agreement far below `0.90`. Default validation does not even compute κ.  
    **Fix:** Compute required agreement statistics automatically and block freeze below the preregistered thresholds.

18. **Should-fix — reparenting bypasses frozen-dataset guards.** [0003_research_tables.py:38](/Users/a1/qurylys_ai/backend/alembic/versions/0003_research_tables.py:38)  
    Update a frozen variant’s `sample_id` to a sample in a draft dataset → guard checks only `NEW.sample_id` and permits removal from the frozen dataset.  
    **Fix:** Check both OLD and NEW parent datasets on updates and lock the relevant parent rows.

19. **Should-fix — TRUNCATE and owner DDL bypass immutability.** [0003_research_tables.py:26](/Users/a1/qurylys_ai/backend/alembic/versions/0003_research_tables.py:26)  
    `TRUNCATE llm_call_ledger` → row triggers do not execute and recorded spend becomes zero. The default owner-capable database account can also disable triggers with `ALTER TABLE`.  
    **Fix:** Use a non-owner runtime role without TRUNCATE/DDL privileges and restrict append-only tables to INSERT/SELECT.

20. **Should-fix — configs remain mutable after a pilot references them.** [0003_research_tables.py:74](/Users/a1/qurylys_ai/backend/alembic/versions/0003_research_tables.py:74)  
    Complete a pilot, then edit that draft config’s prompt/parameters in place → the old pilot now appears to validate the changed configuration, contrary to DATA_MODEL.  
    **Fix:** Reject experimental-input changes once any run references the config; permit only freeze bookkeeping.

21. **Should-fix — resume resets the retry allowance.** [research/runner.py:199](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:199)  
    Two infra attempts occur, worker dies, resume starts the loop again → three additional attempts are permitted, producing five under a three-attempt policy.  
    **Fix:** Bound remaining attempts using the durable attempt count and the frozen orphan policy.

22. **Should-fix — normal Celery startup has no provider factory.** [research/tasks.py:35](/Users/a1/qurylys_ai/backend/src/qurylys/research/tasks.py:35)  
    Start the worker normally and enqueue an API research run → `_provider_factory` remains `None` → task raises before executing any call. Registration currently occurs in the CLI process.  
    **Fix:** Register the production factory during worker initialization.

23. **Should-fix — a young orphan can leave a run permanently stranded.** [research/tasks.py:49](/Users/a1/qurylys_ai/backend/src/qurylys/research/tasks.py:49), [research/runner.py:383](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:383)  
    Last call crashes; redelivery happens before the 1,900-second orphan timeout → no pending calls, one started call, no `max_calls` stop → no follow-up task is scheduled.  
    **Fix:** Schedule a delayed continuation when unfinished leases remain.

24. **Should-fix — mutable model aliases can be frozen.** [research/freeze.py:120](/Users/a1/qurylys_ai/backend/src/qurylys/research/freeze.py:120)  
    Freeze `qwen3:latest` with no digest, or an undated hosted alias → accepted; changing the deployed model between batches preserves the same freeze identity.  
    **Fix:** Require immutable hosted snapshots/local digests and verify the deployed identity before calls.

25. **Should-fix, WIP — analysis admits pilot and unfrozen runs.** [research/analysis.py:225](/Users/a1/qurylys_ai/backend/src/qurylys/research/analysis.py:225)  
    Analyze a completed pilot → completeness checks pass and exports contain confirmatory contrast decisions despite ANALYSIS_PLAN permitting only frozen final runs.  
    **Fix:** Require `kind="final"`, a valid bound freeze, and matching analysis artifacts before confirmatory analysis.
