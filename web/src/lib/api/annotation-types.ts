/** Wire types of /api/v1/eval (mirror of backend/src/qurylys/annotation/dto.py). */
export type AnnotationSchema = "contract_v1" | "boq_v1";
export type AnnotationMode = "blind" | "assisted";
export type AnnotatorRole = "A" | "B";
export type LabelFlag = "value" | "not_present" | "ambiguous";
export type DocumentStatus = "unassigned" | "in_progress" | "disputed" | "resolved";

/** Page is 1-based; bbox is [x0, y0, x1, y1] in PDF points, top-left origin, already rotated. */
export interface AnnotationEvidence {
  page_no: number;
  bbox?: [number, number, number, number] | null;
  text?: string | null;
}
export interface TaskCreate {
  name: string;
  project_id: string;
  document_ids: string[];
  schema: AnnotationSchema;
  mode: AnnotationMode;
  guideline_version: string;
  boq_sample_pages?: number;
  annotators_required?: 1 | 2;
}
export interface TaskProgress {
  docs: number;
  labelled_by_A: number;
  labelled_by_B: number;
  disputed: number;
  resolved: number;
}
export interface AnnotationTask {
  id: string;
  name: string;
  project_id: string;
  schema: AnnotationSchema;
  mode: AnnotationMode;
  guideline_version: string;
  status: "open" | "closed";
  boq_sample_pages: number;
  /** 1 = a single annotator (role A) resolves units; absent on old payloads = 2. */
  annotators_required?: 1 | 2;
  created_at: string;
  progress: TaskProgress;
}
export interface Assignment {
  id: string;
  document_id: string;
  annotator: string;
  role: AnnotatorRole;
  submitted: boolean;
  created_at: string;
}
export interface TaskDocument {
  document_id: string;
  filename: string;
  doc_type: string;
  pages: number | null;
  /** Document.language; absent on older servers. */
  language?: string;
  sampled_pages: number[] | null;
  assignments: Assignment[];
  status: DocumentStatus;
}
export interface TaskDetail extends AnnotationTask {
  documents: TaskDocument[];
}
export interface LabelIn {
  field_name: string;
  line_key: string;
  flag: LabelFlag;
  raw_value?: string | null;
  evidence?: AnnotationEvidence | null;
  /** Optional annotator note, at most 2000 characters. */
  comment?: string | null;
}
export interface LabelsSubmit {
  annotator: string;
  role: AnnotatorRole;
  labels: LabelIn[];
  submit: boolean;
}
export interface LabelOut {
  id: string;
  document_id: string;
  annotator: string;
  role: "A" | "B" | "adjudicator";
  field_name: string;
  line_key: string;
  flag: LabelFlag;
  raw_value: string | null;
  canonical_value: string | null;
  evidence: AnnotationEvidence | null;
  mode: AnnotationMode;
  guideline_version: string;
  rationale: string | null;
  comment: string | null;
  supersedes_id: string | null;
  submitted: boolean;
  created_at: string;
}
export interface LabelsSaved {
  saved: LabelOut[];
  submitted: boolean;
}
export interface FormField {
  name: string;
  value_type: string;
  scored: boolean;
}
/** Present ONLY for assisted tasks; `null` for blind ones. */
export interface SystemValues {
  extraction_run_id: string | null;
  fields: {
    field_name: string;
    raw_value: string | null;
    normalized_value: string | null;
    confidence: number | null;
    method: string;
  }[];
  boq_lines: {
    page_no: number;
    row_index: number;
    row_kind: string;
    item_code: string | null;
    description: string | null;
    unit: string | null;
    quantity: string | null;
    unit_price: string | null;
    line_total: string | null;
    row_bbox: number[];
  }[];
}
export interface AnnotationForm {
  task_id: string;
  document_id: string;
  schema: AnnotationSchema;
  mode: AnnotationMode;
  guideline_version: string;
  pages: number | null;
  sampled_pages: number[] | null;
  fields: FormField[];
  row_kinds: string[] | null;
  labels: LabelOut[];
  submitted: boolean;
  system: SystemValues | null;
}
export interface UnitRef {
  document_id: string;
  field_name: string;
  line_key: string;
}
export interface Dispute {
  unit: UnitRef;
  a: LabelOut | null;
  b: LabelOut | null;
}
export interface AdjudicationCreate {
  annotator: string;
  unit: UnitRef;
  expected_basis: { a_id: string | null; b_id: string | null; adjudication_id: string | null };
  flag: LabelFlag;
  raw_value?: string | null;
  rationale: string;
  evidence?: AnnotationEvidence | null;
  comment?: string | null;
}
export interface FieldAgreement {
  field_name: string;
  n: number;
  agreed: number;
  percent: number | null;
  kappa: number | null;
}
export interface Agreement {
  /** false for single-annotator tasks (reason "single_annotator"); absent = true. */
  applicable?: boolean;
  reason?: string | null;
  docs_with_both?: number | null;
  fields?: FieldAgreement[];
}
export interface FieldMetrics {
  n: number;
  tp: number;
  fp: number;
  fp_wrong: number;
  fp_spurious: number;
  fn: number;
  tn: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  accuracy: number | null;
  ci95: Record<string, [number, number] | number[] | null>;
  excluded_ambiguous: number;
  disputed: number;
  pending: number;
}
export interface LineMetrics {
  gold_lines: number;
  matched: number;
  matched_by_item_code: number;
  matched_by_order: number;
  unmatched_gold: number;
  spurious_predicted: number;
  line_recall: number | null;
  line_recall_ci95: number[] | null;
  line_recall_by_item_code: number | null;
}
export interface GroupMetrics {
  docs: number;
  fields: Record<string, FieldMetrics>;
  lines?: LineMetrics | null;
}
export interface ScoreResult {
  schema: AnnotationSchema;
  mode: AnnotationMode;
  assisted_biased: boolean;
  gold_complete: boolean;
  single_annotator?: boolean;
  docs_total: number;
  docs_scored: number;
  docs_without_extraction: number;
  docs_filtered_out: number;
  groups: Record<string, GroupMetrics>;
  warnings: string[];
  /** method group -> document language (ru|kk|mixed|und) -> metrics. Absent on older runs. */
  by_document_language?: Record<string, Record<string, GroupMetrics>>;
  /** method group -> evidence page language (ru|kk|und) -> field metrics. Absent on older runs. */
  by_evidence_language?: Record<string, Record<string, GroupMetrics>>;
  evidence_language?: EvidenceLanguageInfo | null;
}
export interface EvidenceLanguageInfo {
  rule: Record<string, unknown>;
  units: Record<string, number>;
  unavailable_documents: number;
}
export interface ScoreRun {
  id: string;
  task_id: string;
  mode: AnnotationMode;
  method_filter: string | null;
  run_ids: Record<string, unknown>;
  normalization_version: string;
  normalization_sha256: string;
  matching_version: string;
  gold_complete: boolean;
  result: ScoreResult;
  created_at: string;
}
