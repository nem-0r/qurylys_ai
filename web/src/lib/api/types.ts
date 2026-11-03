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
export interface Project {
  id: string;
  name: string;
  description: string;
  created_at: string;
  language: Language;
}
export interface Job {
  id: string;
  document_id: string;
  status: JobStatus;
  message?: string;
}
export interface DocumentRecord {
  id: string;
  project_id: string;
  name: string;
  kind: "contract" | "boq";
  language: Language;
  file_url?: string;
}
export interface DocumentPage {
  page: number;
  width: number;
  height: number;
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
  action: "approve" | "correct";
  value?: string;
  reason?: string;
}
export interface Review extends ReviewInput {
  id: string;
  created_at: string;
}
export interface ExtractedField {
  id: string;
  key: FieldKey;
  value: string;
  type: "string" | "date" | "decimal";
  method: "rule" | "ocr" | "llm" | "vlm";
  validation: "valid" | "review" | "invalid";
  evidence?: PdfEvidence;
  reviews: Review[];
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
}
