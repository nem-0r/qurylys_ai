import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api/client";
import type { ExtractedField, Finding, FindingsPage } from "./api/types";
import type { ReviewSession, SessionDecisionInput } from "./api/review-types";
import { resumeReviewedSession, reviewRoutesUnavailable } from "./reviews";

const input: SessionDecisionInput = { decision: "correct", finding_id: "finding", expected_version: 1, field_id: "field", corrected_value: "9007199254740993.02", expected_field_seq: 3 };
const finding = { id: "finding", project_id: "project", validation_run_id: "run", version: 1, status: "open" } as Finding;
const snapshot = { documentId: "doc", reviewSeq: 3 };
beforeEach(() => {
  vi.spyOn(api, "finding").mockResolvedValue(finding);
  vi.spyOn(api, "findingsPage").mockResolvedValue({ run: { id: "run" } } as FindingsPage);
  vi.spyOn(api, "fields").mockResolvedValue([{ id: "field", review_seq: 3 }] as ExtractedField[]);
  vi.spyOn(api, "resumeReview").mockResolvedValue({ session_id: "session" } as ReviewSession);
});
afterEach(() => vi.restoreAllMocks());

describe("session correction preflight", () => {
  it("checks the latest run, finding version and displayed field sequence before resume", async () => {
    await resumeReviewedSession("project", "session", input, snapshot);
    expect(api.finding).toHaveBeenCalledWith("finding");
    expect(api.findingsPage).toHaveBeenCalledWith("project");
    expect(api.fields).toHaveBeenCalledWith("doc");
    expect(api.resumeReview).toHaveBeenCalledWith("session", input);
  });
  it.each([
    { finding: { validation_run_id: "superseded" } },
    { finding: { version: 2 } },
    { finding: { status: "dismissed" } },
    { finding: { project_id: "other" } },
    { fieldSeq: 4 }, { missingField: true }, { noRun: true },
  ])("rejects detectable stale state without sending a correction: %o", async (change) => {
    if (change.finding) vi.mocked(api.finding).mockResolvedValue({ ...finding, ...change.finding } as Finding);
    if (change.fieldSeq) vi.mocked(api.fields).mockResolvedValue([{ id: "field", review_seq: change.fieldSeq }] as ExtractedField[]);
    if (change.missingField) vi.mocked(api.fields).mockResolvedValue([]);
    if (change.noRun) vi.mocked(api.findingsPage).mockResolvedValue({ run: null } as FindingsPage);
    await expect(resumeReviewedSession("project", "session", input, snapshot)).rejects.toMatchObject({ status: 409 });
    expect(api.resumeReview).not.toHaveBeenCalled();
  });
  it("does not submit when a freshness read fails or the displayed sequence is absent", async () => {
    vi.mocked(api.finding).mockRejectedValue(new Error("offline"));
    await expect(resumeReviewedSession("project", "session", input, snapshot)).rejects.toThrow("offline");
    await expect(resumeReviewedSession("project", "session", input)).rejects.toThrow();
    expect(api.resumeReview).not.toHaveBeenCalled();
  });
  it("keeps confirmation on the backend's existing optimistic-version path", async () => {
    const confirm = { decision: "confirm" as const, finding_id: "finding", expected_version: 1 };
    await resumeReviewedSession("project", "session", confirm);
    expect(api.finding).not.toHaveBeenCalled();
    expect(api.resumeReview).toHaveBeenCalledWith("session", confirm);
  });
  it("never upgrades the checkpoint version to a newer displayed field version", async () => {
    await expect(resumeReviewedSession("project", "session", input, { ...snapshot, reviewSeq: 4 })).rejects.toMatchObject({ status: 409 });
    expect(api.finding).not.toHaveBeenCalled();
    expect(api.resumeReview).not.toHaveBeenCalled();
  });
  it.each([undefined, -1, 0.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1])("rejects an invalid expected field sequence before transport: %s", async (expected_field_seq) => {
    await expect(resumeReviewedSession("project", "session", { ...input, expected_field_seq }, snapshot)).rejects.toThrow("нет версии");
    expect(api.finding).not.toHaveBeenCalled();
    expect(api.resumeReview).not.toHaveBeenCalled();
  });
  it("distinguishes missing runtime routes from a nonexistent saved session", () => {
    expect(reviewRoutesUnavailable(new ApiError(404, { status: 404, title: "Not found", type: "https://qurylys.local/errors/http-404" }))).toBe(true);
    expect(reviewRoutesUnavailable(new ApiError(404, { status: 404, title: "Review session not found", type: "https://qurylys.local/errors/not-found" }))).toBe(false);
    expect(reviewRoutesUnavailable(new Error("offline"))).toBe(false);
  });
});
