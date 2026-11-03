# Doc-consistency review backlog (W1-03, 2026-11-03)
W1 code items (1,2,6,9,10,12,13,14,19 + Redis noeviction) were sent to backend agent; docs to be synced after W1 code lands.

## Must resolve BEFORE gold labelling / freeze (W2, owner: opus:research-engineer)
- R3 BoQ gold/scoring: add line_key/row_index to gold & field_score; fix line-matching rule (by item_code, then order) before labelling.
- R4 One experiment model: experiment_config 1:N experiment_run with run.kind (pilot|final), config.derived_from; align BP diagram, DM, API (start pilot, resume, cancel).
- R5 llm_call_ledger for ALL hosted calls (extraction, research, chat); BudgetGuard reads it; default budget env 3 USD, owner raises.
- R7 analysis_plan artifact (primary contrasts, multiple-comparison policy, repetition collapsing before bootstrap, n=2000, seed, CI method, stratify by doc_type) hashed at freeze.
- R8 language-invariant canonical_value + per-field normalization map (legal forms ТОО/ЖШС, units, dates), validated on pilot.
- R23 append-only gold_label(annotator, value, ts) + excluded status; blind A/B.
- R24 pilot = separate dataset, disjoint source docs; provenance columns (origin, file_sha256, text_verified_by/at).
- R25/26 experiment_config.hosted_opt_in, dataset.hosted_use_permitted; naming allow_hosted_llm.
- R27 two experiments × 540 (hosted + local) = 1080 calls; remove "reduced set" fallbacks.
- R28 one adjudicator (not the author alone).
- R29 store prompt template text in config, rendered payload per call.
- R30 per-call attempts, failure_kind model|infra; report with/without infra failures.
- R31 temperature > 0 frozen (else repeats are vacuous) or declare deterministic; distinct seeds.
- R32 stratify by doc_type, no pooled headline; precise definitions of hallucinated/wrong_field/missing.
- R38 VAT by supply date: if contract spans 2026-01-01 or date missing → try both, expert review.

## Should-fix docs (haiku:docs-writer after W1)
11 cut order (DEC D9 authoritative), 15 finding status enum, 16 finding tables (subject_key, finding_event, validation_run), 17 BoQ review/raw columns, 18 audit_event table, 20 stage names (SA vocabulary), 21 retry policy, 22 paired_diffs sign, 33 missing endpoints, 34 tool names + graph, 35 LangChain via BudgetGuard callback, 36 remove package completeness from v1, 37 $3 gate enforcement, 39 upload limit + error-code table, 40 nits.
