import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PendingReview, SessionDecisionInput } from "./review-types";
import { reviewDecisions, sessionDecision } from "../reviews";

export const pendingFixture: PendingReview = {
  type: "finding_review", session_id: "session", evidence: [], model_suggestion: null,
  finding: { id: "finding", subject_key: "subject", rule_id: "rule.v1", category: "requires_review", severity: "warning", explanation: "Review", expected: "9007199254740993.01", actual: "0", details: {}, affected_fields: ["total_amount"], affected_lines: [], document_id: "doc", status: "open", version: 3, field_ids: ["field"], field_seqs: { field: 0 } },
  suggested_action: { decision: "correct", corrected_value: "9007199254740993.01", source: "rule" },
  allowed_decisions: ["confirm", "dismiss", "correct"], progress: { decisions_made: 0, open_in_queue: 1 },
};
const invalidCheckpointSeqs: (Record<string, number> | undefined)[] = [undefined, {}, { field: -1 }, { field: 1.5 }, { field: NaN }, { field: Infinity }, { field: Number.MAX_SAFE_INTEGER + 1 }];
beforeEach(() => vi.resetModules());
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe("session decisions", () => {
  it("uses the displayed finding/version and only the human's explicit correction", () => {
    expect(sessionDecision(pendingFixture, "confirm", "  checked  ")).toEqual({ decision: "confirm", finding_id: "finding", expected_version: 3, comment: "checked" });
    expect(sessionDecision(pendingFixture, "correct", "", { fieldId: "field", value: "9007199254740993.02" })).toEqual({ decision: "correct", finding_id: "finding", expected_version: 3, comment: null, field_id: "field", corrected_value: "9007199254740993.02", expected_field_seq: 0 });
  });
  it("uses the selected field's checkpoint sequence, including nonzero revisions", () => {
    const pending = { ...pendingFixture, finding: { ...pendingFixture.finding, field_ids: ["field", "other"], field_seqs: { field: 0, other: 7 } } };
    expect(sessionDecision(pending, "correct", "", { fieldId: "other", value: "2" }).expected_field_seq).toBe(7);
  });
  it.each(invalidCheckpointSeqs)("fails closed for absent or invalid checkpoint sequences: %o", (field_seqs) => {
    const pending = { ...pendingFixture, finding: { ...pendingFixture.finding, field_seqs } };
    expect(() => sessionDecision(pending, "correct", "", { fieldId: "field", value: "2" })).toThrow("нет версии");
    expect(sessionDecision(pending, "confirm", "")).not.toHaveProperty("expected_field_seq");
    expect(sessionDecision(pending, "dismiss", "")).not.toHaveProperty("expected_field_seq");
  });
  it("never offers a correction without a linked field or a decision outside allowed_decisions", () => {
    expect(reviewDecisions({ ...pendingFixture, finding: { ...pendingFixture.finding, field_ids: [] } })).toEqual(["confirm", "dismiss"]);
    expect(reviewDecisions({ ...pendingFixture, allowed_decisions: ["dismiss"] })).toEqual(["dismiss"]);
    expect(() => sessionDecision({ ...pendingFixture, allowed_decisions: ["dismiss"] }, "confirm", "")).toThrow();
  });
  it("rejects unlinked fields, empty values and API length violations before sending", () => {
    for (const correction of [undefined, { fieldId: "other", value: "1" }, { fieldId: "field", value: "  " }, { fieldId: "field", value: "a".repeat(501) }]) {
      expect(() => sessionDecision(pendingFixture, "correct", "", correction)).toThrow();
    }
    expect(() => sessionDecision(pendingFixture, "confirm", "a".repeat(2001))).toThrow();
    expect(sessionDecision(pendingFixture, "correct", "", { fieldId: "field", value: "a".repeat(500) }).corrected_value).toHaveLength(500);
  });
});

describe("review API transport", () => {
  it("recovers a stalled checkpoint with one explicit POST and no browser token", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    const fetch = vi.fn().mockResolvedValue(Response.json({ session_id: "s", resumable: false, status: "pending_decision" }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    expect((await api.recoverReview("s/a")).status).toBe("pending_decision");
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/reviews/s%2Fa/recover");
    expect(fetch.mock.calls[0][1].method).toBe("POST");
    expect(fetch.mock.calls[0][1].headers.get("Authorization")).toBeNull();
  });
  it("starts, restores and resumes via authenticated real endpoints, preserving strings and versions", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001");
    vi.stubEnv("QURYLYS_API_TOKEN", "synthetic-token");
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({ session_id: "s", status: "pending_decision" })));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    await api.startReview("p/a", "key-1"); await api.reviewSession("s/a");
    expect(fetch.mock.calls[0][1].headers.get("Idempotency-Key")).toBe("key-1");
    const input = sessionDecision(pendingFixture, "correct", "По оригиналу", { fieldId: "field", value: "9007199254740993.02" });
    await api.resumeReview("s/a", input);
    expect(JSON.parse(fetch.mock.calls[2][1].body).expected_field_seq).toBe(0);
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(["/api/v1/projects/p%2Fa/reviews", "/api/v1/reviews/s%2Fa", "/api/v1/reviews/s%2Fa/resume"]);
    expect(fetch.mock.calls[0][1].method).toBe("POST");
    expect(fetch.mock.calls[2][1]).toMatchObject({ method: "POST", body: JSON.stringify(input), redirect: "error" });
    for (const [, init] of fetch.mock.calls) expect(init.headers.get("Authorization")).toBeNull();
  });
  it.each([409, 422, 503])("preserves %i errors without automatic resume replay or mock fallback", async (status) => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    const fetch = vi.fn().mockResolvedValue(Response.json({ title: "Decision rejected" }, { status }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    await expect(api.resumeReview("s", sessionDecision(pendingFixture, "confirm", ""))).rejects.toMatchObject({ status });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("synthetic session lifecycle", () => {
  async function mock() { vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true"); return (await import("./client")).api; }
  it("starts paused with no fabricated history, applies a decision and preserves report/checkpoint", async () => {
    const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
    const api = await mock();
    const started = await api.startReview("demo-project");
    expect(started.status).toBe("pending_decision"); expect(started.history).toEqual([]);
    expect(started.pending?.model_suggestion).toBeNull();
    const done = await api.resumeReview(started.session_id, sessionDecision(started.pending!, "dismiss", "Синтетический пример"));
    expect(done.status).toBe("completed"); expect(done.progress.decisions_applied).toBe(1);
    expect(done.history[0]).toMatchObject({ decision: "dismiss", comment: "Синтетический пример", actor: "local", outcome: "applied" });
    expect(done.report?.counts.by_status).toEqual({ dismissed: 1 });
    expect(await api.reviewSession(started.session_id)).toEqual(done);
    expect(started.history).toEqual([]);
    await expect(api.resumeReview(done.session_id, sessionDecision(started.pending!, "confirm", ""))).rejects.toMatchObject({ status: 409 });
    expect(fetch).not.toHaveBeenCalled();
  });
  it("records rejected stale decisions and refreshes the pending version without silently applying", async () => {
    const api = await mock();
    const s = await api.startReview("demo-project");
    const input = sessionDecision(s.pending!, "confirm", "stale");
    input.expected_version = 999;
    await expect(api.resumeReview(s.session_id, input)).rejects.toMatchObject({ status: 409 });
    const fresh = await api.reviewSession(s.session_id);
    expect(fresh.status).toBe("pending_decision"); expect(fresh.history[0].outcome).toBe("rejected");
    expect(fresh.progress.decisions_applied).toBe(0);
    expect((await api.resumeReview(s.session_id, sessionDecision(fresh.pending!, "confirm", ""))).status).toBe("completed");
  });
  it("isolates projects, unknown sessions and empty demo projects", async () => {
    const api = await mock();
    const project = await api.createProject({ name: "Empty synthetic", description: null });
    const session = await api.startReview(project.id);
    expect(session.project_id).toBe(project.id); expect(session.pending).toBeNull();
    expect(session.report?.counts.total).toBe(0); expect(session.history).toEqual([]);
    expect((await api.startReview("demo-project")).pending).not.toBeNull();
    await expect(api.reviewSession("unknown")).rejects.toMatchObject({ status: 404 });
  });
  it("rejects duplicate concurrent submissions without a second audit decision", async () => {
    const api = await mock(); const session = await api.startReview("demo-project");
    const input: SessionDecisionInput = sessionDecision(session.pending!, "confirm", "once");
    const results = await Promise.allSettled([api.resumeReview(session.session_id, input), api.resumeReview(session.session_id, input)]);
    expect(results.map((r) => r.status).sort()).toEqual(["fulfilled", "rejected"]);
    expect((await api.reviewSession(session.session_id)).history).toHaveLength(1);
  });
});
