export const JOB_STATUSES = [
  "PENDING",
  "QUEUED",
  "PROCESSING",
  "COMPLETED",
  "PARTIALLY_COMPLETED",
  "FAILED",
  "CANCELLED",
  "RETRYING",
] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];
export type Language = "ru" | "kk" | "mixed";
export interface ProjectCreate {
  name: string;
  description: string | null;
  allow_hosted_llm?: boolean;
}
export type ProjectPatch = Partial<ProjectCreate>;
export type ProjectArchiveFilter = "active" | "archived" | "all";
export interface Project extends ProjectCreate {
  id: string;
  allow_hosted_llm: boolean;
  archived_at?: string | null;
  document_count: number;
  created_at: string;
}
export interface CursorPage<T> {
  items: T[];
  next_cursor: string | null;
}
export interface JobStage {
  stage: string;
  status: "succeeded" | "failed" | "skipped";
  duration_ms: number | null;
  error_code: string | null;
}
export interface Job {
  id: string;
  document_id: string | null;
  scope: string;
  kind: string;
  status: JobStatus;
  cancel_requested: boolean;
  attempts: number;
  error: { category: string | null; message: string | null } | null;
  stage_timings: Record<string, unknown> | null;
  latest_attempt_no?: number | null;
  stages?: JobStage[];
  created_at: string;
  finished_at: string | null;
}
export interface DocumentRecord {
  id: string;
  project_id: string;
  filename_original: string;
  doc_type: string;
  language: string;
  sha256: string;
  size_bytes: number;
  page_count: number | null;
  status: string;
  created_at: string;
  file_url?: string;
  /** Missing means an older API; null explicitly means this document has no job. */
  latest_job?: Pick<Job, "id" | "kind" | "status" | "finished_at"> | null;
  index_status?: string;
}
export interface DocumentPage {
  page_no: number;
  width: number;
  height: number;
  rotation: number;
  has_text_layer: boolean;
  is_probably_scanned: boolean;
}
export interface Evidence {
  page_no: number;
  bbox: [number, number, number, number];
  page_width: number;
  page_height: number;
  text_span: string | null;
  source: string;
}
export type FieldKey =
  | "contract_number"
  | "contract_date"
  | "customer"
  | "contractor"
  | "total_amount"
  | "currency"
  | "completion_deadline"
  | "item_code"
  | "description"
  | "unit"
  | "quantity"
  | "unit_price"
  | "line_total";
export interface ReviewInput {
  action: "approve" | "correct" | "reject";
  expected_seq: number;
  value?: string;
  reason_code?:
    | "ocr_error"
    | "wrong_value"
    | "wrong_field"
    | "formatting"
    | "other";
  comment?: string;
}
export interface Review {
  id: string;
  field_id: string;
  seq: number;
  action: ReviewInput["action"];
  corrected_value: string | null;
  resulting_value: string | null;
  reason_code: string | null;
  comment: string | null;
  reviewer: string;
  /** Present only on a correction POST receipt, not immutable review history. */
  revalidation?: { status: "completed" | "incomplete" | "failed" | "unconfirmed"; run_id: string | null } | null;
  created_at: string;
}
export interface ExtractedField {
  id: string;
  field_name: string;
  value_type: string;
  raw_value: string | null;
  normalized_value: string | null;
  current_value: string | null;
  candidate_value: string | null;
  review_seq: number;
  method: string;
  rule_id: string | null;
  uncalibrated_confidence: string | null;
  evidence_status: string;
  /** Extraction review flags (ocr_low_quality, amount_words_mismatch, match:fuzzy ...). Older API processes omit it. */
  flags?: string[];
  evidence: Evidence[];
  validation_status: "ok" | "warning" | "error" | "unchecked";
  reviews: Review[];
  /** Older API processes may omit the inline-history truncation flag. */
  reviews_truncated?: boolean;
}
export interface FieldsResponse {
  extraction_run_id: string | null;
  fields: ExtractedField[];
}
export interface BoqCell {
  text: string;
  bbox: number[] | null;
  page_no: number;
}
export interface BoqLine {
  id: string;
  row_index: number;
  row_kind: string;
  page_no: number;
  item_code: string | null;
  description: string | null;
  unit_raw: string | null;
  unit_normalized: string | null;
  quantity: string | null;
  unit_price: string | null;
  line_total: string | null;
  quantity_raw: string | null;
  unit_price_raw: string | null;
  line_total_raw: string | null;
  section: string | null;
  method: string;
  table_mode: string;
  parse_flags: string[];
  row_bbox: number[];
  cells: Record<string, BoqCell>;
  page_width: number;
  page_height: number;
}
export interface BoqLinesResponse {
  extraction_run_id: string | null;
  lines: BoqLine[];
}
export const FINDING_CATEGORIES = [
  "missing",
  "arithmetic_mismatch",
  "unsupported_value",
  "document_inconsistency",
  "requires_review",
] as const;
export type FindingCategory = (typeof FINDING_CATEGORIES)[number];
export type FindingStatus = "open" | "confirmed" | "dismissed" | "resolved_by_correction";
export type FindingUserStatus = Exclude<FindingStatus, "resolved_by_correction">;
export interface FindingEvidence {
  document_id: string;
  page_no: number;
  bbox: number[];
  label: string | null;
  text: string | null;
  page_width: number | null;
  page_height: number | null;
}
export interface FindingEvent {
  seq: number;
  event_type: string;
  from_status: string | null;
  to_status: string;
  actor: string;
  comment: string | null;
  created_at: string;
}
export interface Finding {
  id: string;
  validation_run_id: string;
  project_id: string;
  document_id: string | null;
  category: string;
  severity: string;
  rule_id: string;
  subject_key: string;
  explanation: string;
  expected: string | null;
  actual: string | null;
  details: Record<string, unknown>;
  affected_fields: string[];
  /** Zero-based BoqLine.row_index values, not printed position codes. */
  affected_lines: number[];
  affected_field_ids: string[];
  affected_boq_line_ids: string[];
  evidence: FindingEvidence[];
  provenance: string;
  status: FindingStatus;
  version: number;
  previous_finding_id: string | null;
  created_at: string;
  updated_at: string;
  events: FindingEvent[] | null;
}
export interface FindingPatch {
  status: FindingUserStatus;
  expected_version: number;
  comment?: string | null;
}
export interface FindingCounts {
  total: number;
  by_category: Record<string, number>;
  by_severity: Record<string, number>;
  by_status: Record<string, number>;
}
export interface ValidationRun {
  id: string;
  project_id: string;
  status: string;
  rules_version: string;
  counts: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}
export interface FindingsPage extends CursorPage<Finding> {
  counts: FindingCounts;
  run: ValidationRun | null;
}
export interface FindingFilters {
  category?: string;
  severity?: string;
  status?: string;
}
export interface FindingsOptions extends FindingFilters {
  cursor?: string | null;
  run_id?: string;
}
export type { Experiment, ExperimentStatus } from "./research-types";
export { EXPERIMENT_STATUSES } from "./research-types";
export interface UploadResponse {
  document_id: string;
  job_id: string;
  job: Job;
}
