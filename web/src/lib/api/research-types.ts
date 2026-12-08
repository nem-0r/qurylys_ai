/** Wire contracts from api/v1/research.py. No DB-only fields are implied here. */
export const EXPERIMENT_STATUSES = ["draft", "frozen", "superseded"] as const;
export type ExperimentStatus = (typeof EXPERIMENT_STATUSES)[number];
export const RUN_STATUSES = [
  "planned",
  "in_progress",
  "paused",
  "completed",
  "incomplete",
  "failed",
  "cancelled",
] as const;
export type RunStatus = (typeof RUN_STATUSES)[number];
export type RunKind = "pilot" | "final";
export const CONDITIONS = [
  "RU_STANDARD",
  "RU_VARIANT",
  "KZ_STANDARD",
  "KZ_VARIANT",
  "MIXED_STANDARD",
  "MIXED_VARIANT",
] as const;
export type Condition = (typeof CONDITIONS)[number];
export type CallStatus = "pending" | "started" | "terminal";
export type CallOutcome =
  "ok" | "invalid_json" | "schema_error" | "infra_failure";
export type JsonObject = Record<string, unknown>;
// The backend derives 60-bit seeds. Keep unsafe JSON integers as strings for exact display.
export type Seed = number | string;
export interface Experiment {
  id: string;
  name: string;
  path: "A" | "B";
  status: ExperimentStatus;
  provider: string;
  model_id: string;
  is_hosted: boolean;
  hosted_opt_in: boolean;
  prompt_version: string;
  call_order_seed: Seed;
  model_seed: Seed;
  bootstrap_seed: Seed;
  repetitions: number;
  budget_cap_usd: string | null;
  derived_from_id: string | null;
  freeze_sha256: string | null;
  freeze_manifest: JsonObject | null;
  frozen_at: string | null;
  created_at: string;
}
export interface ExperimentCreate {
  name: string;
  prompt_version: string;
  provider: string;
  model_id: string;
  prompt_template_text: JsonObject;
  output_schema: JsonObject;
  model_version?: string | null;
  model_digest?: string | null;
  path?: "A" | "B";
  is_hosted?: boolean;
  hosted_opt_in?: boolean;
  params?: JsonObject;
  glossary_id?: string | null;
  derived_from_id?: string | null;
  budget_cap_usd?: string | null;
  repetitions?: number;
  bootstrap_resamples?: number;
}
export interface FreezeInput {
  normalization_sha256: string;
  scoring_sha256: string;
  normalization_version?: string | null;
  dataset_id?: string | null;
  software_versions?: JsonObject | null;
  frozen_by?: string;
}
export interface RunCreate {
  kind: RunKind;
  dataset_id?: string | null;
}
export interface ResearchRun {
  id: string;
  config_id: string;
  dataset_id: string;
  kind: RunKind;
  status: RunStatus;
  planned_calls: number;
  failure_reason: string | null;
}
export interface RunProgress {
  run_id: string;
  config_id: string;
  dataset_id: string;
  kind: RunKind;
  status: RunStatus;
  failure_reason: string | null;
  planned_calls: number;
  by_status: Record<CallStatus, number>;
  by_outcome: Partial<Record<CallOutcome, number>>;
  cost_usd: string;
}
export interface ResearchCall {
  id: string;
  order_position: number;
  sample_ref: string;
  condition: Condition;
  repetition_index: number;
  status: CallStatus;
  attempts: number;
  outcome: CallOutcome | null;
  failure_kind: string | null;
  finish_reason: string | null;
  error: string | null;
  rendered_prompt_sha256?: string;
  latency_ms?: number | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  cost_usd?: string | null;
  raw_text: string | null;
}
export interface CallsOptions {
  limit?: number;
  cursor?: string | null;
  status?: CallStatus;
  include_raw?: boolean;
}
export type RunAction = "start" | "pause" | "resume" | "cancel";

/** Persisted CSV cells are strings, including missing values (""). Never round them. */
export interface ConditionAccuracy {
  analysis_variant: string;
  doc_type: string;
  condition: string;
  field_name: string;
  n_docs: string;
  accuracy: string;
  ci_low: string;
  ci_high: string;
}
export interface AnalysisContrast {
  analysis_variant: string;
  doc_type: string;
  contrast_id: string;
  family: string;
  field_name: string;
  estimate_pp: string;
  ci_low_pp: string;
  ci_high_pp: string;
  B: string;
  bootstrap_seed: string;
  p_boot: string;
  /** product_default exports; thesis_v1 renames the column to p_holm_exploratory. */
  p_holm?: string;
  p_holm_exploratory?: string;
  decision: string;
  n_docs: string;
  n_neg: string;
  n_zero: string;
  n_pos: string;
}
export interface ResearchAnalysis {
  run_id: string;
  analysis_run_ids: string[];
  is_pilot: boolean;
  label: string;
  scoring_version: string;
  analysis_plan_sha256: string;
  code_commit: string | null;
  created_at: string;
  variants: string[];
  condition_accuracy: ConditionAccuracy[];
  contrasts: AnalysisContrast[];
  exports?: string[];
}

export const ANALYSIS_EXPORT_FILES = [
  "analysis.json", "manifest.json", "calls.csv", "field_scores.csv",
  "doc_condition_accuracy.csv", "condition_accuracy.csv", "contrasts.csv",
  "error_categories.csv", "boq_spurious_lines.csv", "agreement.csv",
] as const;
export type AnalysisExportFile = typeof ANALYSIS_EXPORT_FILES[number];
