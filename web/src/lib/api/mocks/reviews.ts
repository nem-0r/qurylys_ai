import { ApiError } from "../client";
import type { ReviewSession, SessionDecisionInput, SessionHistoryEntry } from "../review-types";
import { validationMock } from "./validation";

const sessions = new Map<string, ReviewSession>();
const busy = new Set<string>();
const copy = <T>(value: T): T => structuredClone(value);
function get(id: string): ReviewSession {
  const session = sessions.get(id);
  if (!session) throw new ApiError(404, { status: 404, title: "Synthetic session not found (demo state resets on reload)" });
  return session;
}
async function advance(session: ReviewSession) {
  const data = await validationMock.findingsPage(session.project_id);
  const queue = data.items.filter((f) => f.status === "open" && ["error", "warning"].includes(f.severity));
  session.progress = {
    stage: "load_project_data",
    iteration: session.progress.iteration + 1, decisions_made: session.history.length,
    decisions_applied: session.history.filter((e) => e.outcome === "applied").length,
    open_in_queue: queue.length, validation_status: data.run?.status ?? null,
  };
  const finding = queue[0];
  session.pending = finding ? {
    type: "finding_review", session_id: session.session_id,
    finding: { ...finding, field_ids: finding.affected_field_ids, field_seqs: {} }, evidence: finding.evidence,
    suggested_action: { decision: "confirm", source: "rule" }, model_suggestion: null,
    allowed_decisions: ["confirm", "dismiss"],
    progress: { decisions_made: session.history.length, open_in_queue: queue.length },
  } : null;
  session.status = finding ? "pending_decision" : "completed";
  session.progress.stage = finding ? "human_review" : "done";
  session.report = finding ? null : {
    session_id: session.session_id, project_id: session.project_id, generated_at: new Date().toISOString(),
    validation_run_id: data.run?.id ?? null, validation_status: data.run?.status ?? "unknown",
    complete: data.run?.status === "completed", truncated: false,
    counts: { total: data.counts.total, by_status: data.counts.by_status, by_category: data.counts.by_category },
    decision_counts: Object.fromEntries(["confirm", "dismiss", "correct"].map((decision) => [decision, session.history.filter((h) => h.outcome === "applied" && h.decision === decision).length])),
    decisions: copy(session.history), remaining_open: [], model_assisted_suggestions: [],
    notes: ["Synthetic fixture replay only. No model or deterministic validation was executed."],
  };
}
export const reviewMock = {
  async start(projectId: string): Promise<ReviewSession> {
    await validationMock.validate(projectId);
    const session: ReviewSession = {
      session_id: crypto.randomUUID(), project_id: projectId, status: "starting",
      pending: null, report: null, history: [],
      progress: { stage: "load_project_data", iteration: 0, decisions_made: 0, decisions_applied: 0, open_in_queue: 0, validation_status: null },
    };
    sessions.set(session.session_id, session);
    await advance(session);
    return copy(session);
  },
  async get(id: string): Promise<ReviewSession> { return copy(get(id)); },
  async resume(id: string, input: SessionDecisionInput): Promise<ReviewSession> {
    const session = get(id);
    if (busy.has(id) || !session.pending || session.pending.finding.id !== input.finding_id) {
      throw new ApiError(409, { status: 409, title: "Finding is not pending or session is busy" });
    }
    busy.add(id);
    try {
      const pending = session.pending;
      let problem: SessionHistoryEntry["problem"] = null;
      try {
        if (!pending.allowed_decisions.includes(input.decision)) throw new ApiError(422, { status: 422, title: "Synthetic fixture has no correctable field" });
        await validationMock.updateFinding(input.finding_id, {
          expected_version: input.expected_version, status: input.decision === "confirm" ? "confirmed" : "dismissed", comment: input.comment,
        });
      } catch (error) {
        if (!(error instanceof ApiError)) throw error;
        problem = { status: error.status, slug: "decision-rejected", detail: error.message };
      }
      session.history.push({
        seq: session.history.length + 1, finding_id: input.finding_id, subject_key: pending.finding.subject_key,
        rule_id: pending.finding.rule_id, category: pending.finding.category, decision: input.decision,
        actor: input.reviewer || "local", decided_at: new Date().toISOString(), comment: input.comment ?? null,
        corrected_value: null, outcome: problem ? "rejected" : "applied", problem, model_suggestion_shown: false,
      });
      if (!problem) await validationMock.validate(session.project_id);
      await advance(session);
      if (problem) throw new ApiError(problem.status, { status: problem.status, title: "Decision rejected", detail: problem.detail });
      return copy(session);
    } finally { busy.delete(id); }
  },
};
