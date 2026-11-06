import type { Finding, FindingEvidence } from "./types";

export type ReviewDecision = "confirm" | "dismiss" | "correct";
export interface SessionDecisionInput {
  decision: ReviewDecision;
  finding_id: string;
  expected_version: number;
  comment?: string | null;
  corrected_value?: string | null;
  field_id?: string | null;
  expected_field_seq?: number;
  reviewer?: string;
}
export interface SessionFinding extends Pick<Finding, "id" | "subject_key" | "rule_id" | "category" | "severity" | "explanation" | "expected" | "actual" | "details" | "affected_fields" | "affected_lines" | "document_id" | "status" | "version"> {
  field_ids: string[];
  /** Snapshot at the session interrupt; absent in older saved sessions. */
  field_seqs?: Record<string, number>;
}
export interface ModelSuggestion {
  label: "model_assisted";
  status: string;
  model: string;
  applied: false;
  text?: string;
  citations?: (FindingEvidence & { ref: string })[];
  reason?: string;
  detail?: string;
}
export interface PendingReview {
  type: "finding_review";
  session_id: string;
  finding: SessionFinding;
  evidence: FindingEvidence[];
  suggested_action: { decision: ReviewDecision; corrected_value?: string; reason?: string; source: string };
  model_suggestion: ModelSuggestion | null;
  allowed_decisions: ReviewDecision[];
  progress: { decisions_made: number; open_in_queue: number };
}
export interface SessionHistoryEntry {
  seq: number;
  finding_id: string;
  subject_key: string;
  rule_id: string;
  category: string;
  decision: ReviewDecision;
  actor: string;
  decided_at: string;
  comment: string | null;
  corrected_value: string | null;
  outcome: "applied" | "rejected";
  problem: { status: number; slug: string; detail: string } | null;
  model_suggestion_shown: boolean;
}
export interface SessionReport {
  session_id: string;
  project_id: string;
  generated_at: string;
  validation_run_id: string | null;
  validation_status: string;
  complete: boolean;
  truncated: boolean;
  counts: { total: number; by_status: Record<string, number>; by_category: Record<string, number> };
  decision_counts: Partial<Record<ReviewDecision, number>>;
  decisions: SessionHistoryEntry[];
  remaining_open: { id: string; subject_key: string; rule_id: string; category: string; severity: string }[];
  model_assisted_suggestions: (ModelSuggestion & { subject_key: string })[];
  notes: string[];
}
export type ReviewStatus = "starting" | "pending_decision" | "completed" | "failed" | "stalled";
export interface ReviewSession {
  resumable?: boolean;
  session_id: string;
  project_id: string;
  status: ReviewStatus;
  /** Server error text; only present when status is failed. */
  error?: string | null;
  pending: PendingReview | null;
  progress: { stage?: string; iteration: number; decisions_made: number; decisions_applied: number; open_in_queue: number; validation_status: string | null };
  history: SessionHistoryEntry[];
  report: SessionReport | null;
}
