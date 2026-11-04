# LLMX DB follow-up (no migration was required for the feature to work)

- `extracted_field.method` ('llm') and `evidence_status` ('unlocated') are already allowed by the CHECKs.
- `processing_job` has no `methods` column, so requested methods travel via a marker file in storage
  (`derived/<project>/<doc>/extraction_methods.json`, written by the API right before enqueue).
  Cleaner: add `processing_job.methods text[]` and pass it into `run_job`/`PipelineRunner.run`.
- `STAGE_NAMES` lacks `llm`: the stage timing/error is kept only in `job_attempt.stage_timings/error`
  (key "llm"), not in `job_stage`. Add `llm` to the job_stage CHECK to persist it as a stage row.
