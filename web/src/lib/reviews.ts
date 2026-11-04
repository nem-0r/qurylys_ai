import type { PendingReview, ReviewDecision, SessionDecisionInput } from "./api/review-types";
import { api, ApiError } from "./api/client";
import { ru as defaultRu, type Dictionary } from "./i18n";

export function reviewRoutesUnavailable(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404 && error.problem.type?.split("/").pop() === "http-404";
}

export interface CorrectionSnapshot { documentId: string; reviewSeq: number }
/** Reject detectable stale corrections before calling resume. The server still must
 * enforce these checks atomically; this preflight cannot close a concurrent race. */
export async function resumeReviewedSession(projectId: string, sessionId: string, input: SessionDecisionInput, snapshot?: CorrectionSnapshot, ru: Dictionary = defaultRu) {
  if (input.decision === "correct") {
    if (!snapshot || !input.field_id) throw new Error(ru.reviewSession.invalidCorrection);
    if (typeof input.expected_field_seq !== "number" || !Number.isSafeInteger(input.expected_field_seq) || input.expected_field_seq < 0) throw new Error(ru.reviewSession.correctionSnapshotUnavailable);
    if (input.expected_field_seq !== snapshot.reviewSeq) throw new ApiError(409, { status: 409, title: ru.reviewSession.correctionChanged });
    const [finding, latest, fields] = await Promise.all([
      api.finding(input.finding_id), api.findingsPage(projectId), api.fields(snapshot.documentId),
    ]);
    const field = fields.find((field) => field.id === input.field_id);
    if (finding.project_id !== projectId || finding.validation_run_id !== latest.run?.id || finding.version !== input.expected_version || finding.status !== "open" || !field || field.review_seq !== snapshot.reviewSeq) {
      throw new ApiError(409, { status: 409, title: ru.reviewSession.correctionChanged });
    }
  }
  return api.resumeReview(sessionId, input);
}

/** Never substitute a freshly loaded field version for the session's checkpoint. */
export function correctionFieldSeq(pending: PendingReview, fieldId: string): number | undefined {
  const seq = pending.finding.field_seqs?.[fieldId];
  return typeof seq === "number" && Number.isSafeInteger(seq) && seq >= 0 ? seq : undefined;
}

export function reviewDecisions(pending: PendingReview): ReviewDecision[] {
  return (["confirm", "dismiss", "correct"] as const).filter((decision) =>
    pending.allowed_decisions.includes(decision) && (decision !== "correct" || pending.finding.field_ids.length > 0),
  );
}
/** Build from the currently displayed finding, never from the advisory suggestion. */
export function sessionDecision(pending: PendingReview, decision: ReviewDecision, comment: string, correction?: { fieldId: string; value: string }, ru: Dictionary = defaultRu): SessionDecisionInput {
  if (!reviewDecisions(pending).includes(decision)) throw new Error(ru.reviewSession.invalidDecision);
  if (comment.length > 2000) throw new Error(ru.reviewSession.commentLimit);
  const result: SessionDecisionInput = {
    decision, finding_id: pending.finding.id, expected_version: pending.finding.version,
    comment: comment.trim() || null,
  };
  if (decision === "correct") {
    if (!correction || !pending.finding.field_ids.includes(correction.fieldId) || !correction.value.trim()) throw new Error(ru.reviewSession.invalidCorrection);
    if (correction.value.length > 500) throw new Error(ru.reviewSession.valueLimit);
    const seq = correctionFieldSeq(pending, correction.fieldId);
    if (seq === undefined) throw new Error(ru.reviewSession.correctionSnapshotUnavailable);
    result.field_id = correction.fieldId;
    result.corrected_value = correction.value.trim();
    result.expected_field_seq = seq;
  }
  return result;
}
