import type { PdfEvidence } from "@/lib/bbox";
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
export interface Project extends ProjectCreate {
  id: string;
  allow_hosted_llm: boolean;
  document_count: number;
  created_at: string;
}
export interface CursorPage<T> {
  items: T[];
  next_cursor: string | null;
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
  evidence: Evidence[];
  validation_status: "ok" | "warning" | "error" | "unchecked";
  reviews: Review[];
}
export interface FieldsResponse {
  extraction_run_id: string | null;
  fields: ExtractedField[];
}
export const FINDING_CATEGORIES = [
  "missing",
  "arithmetic",
  "unsupported",
  "inconsistency",
  "expert",
] as const;
export type FindingCategory = (typeof FINDING_CATEGORIES)[number];
export interface Finding {
  id: string;
  category: FindingCategory;
  severity: "info" | "warning" | "critical";
  explanation: string;
  field_ids: string[];
  provenance: string;
  review_status: "open" | "reviewed";
  document_id: string;
  evidence?: PdfEvidence;
}
export interface ToolTrace {
  id: string;
  name: string;
  args: Record<string, unknown>;
  result: unknown;
  status: "running" | "completed" | "failed";
}
export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: { document_id: string; field_id: string }[];
  tools?: ToolTrace[];
}
export const EXPERIMENT_STATUSES = [
  "planned",
  "pilot",
  "in_progress",
  "completed",
  "failed",
  "incomplete",
] as const;
export type ExperimentStatus = (typeof EXPERIMENT_STATUSES)[number];
export interface Experiment {
  id: string;
  name: string;
  status: ExperimentStatus;
  path: "A" | "B";
  model: string;
  prompt_version: string;
  params: Record<string, unknown>;
  frozen: boolean;
  results: ExperimentResult[];
}
export interface ExperimentResult {
  field: FieldKey;
  language: "RU" | "KZ" | "MIXED";
  condition: "STANDARD" | "VARIANT";
  accuracy: number;
  ci95: [number, number];
  sample_size: number;
  errors: Record<
    "missing" | "incorrect" | "wrong_field" | "hallucinated" | "invalid_json",
    number
  >;
}
export interface UploadResponse {
  document_id: string;
  job_id: string;
  job: Job;
}
