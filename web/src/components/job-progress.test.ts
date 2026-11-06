import { apiErrorCopy } from "@/lib/api-error-copy";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { JOB_STATUSES, type Job } from "@/lib/api/types";
import { ApiError } from "@/lib/api/client";
import { ru } from "@/lib/i18n";
import { JobStatusPanel } from "./job-progress";

function render(status: Job["status"], extra: Partial<Parameters<typeof JobStatusPanel>[0]> = {}, cancel_requested = false) {
  return renderToStaticMarkup(createElement(JobStatusPanel, { job: { id: "job", document_id: "doc/a", status, cancel_requested } as Job, cancelling: false, onCancel: () => {}, ...extra }));
}
describe("processing job UI", () => {
  it.each(JOB_STATUSES)("renders real %s and offers cancellation only when active", (status) => {
    const html = render(status);
    expect(html).toContain(ru.jobs[status]);
    expect(html.includes(ru.jobs.cancel)).toBe(["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(status));
  });
  it("keeps a running cancellation visibly pending with no repeat action", () => {
    const html = render("PROCESSING", {}, true);
    expect(html).toContain(ru.jobs.cancelRequested);
    expect(html).toContain(ru.jobs.PROCESSING);
    expect(html).not.toContain(ru.jobs.CANCELLED);
    expect(html).not.toContain(ru.jobs.cancel + "</button>");
    expect(html).toContain('role="status"');
  });
  it("disables duplicate submissions while the request is in flight", () => {
    const html = render("QUEUED", { cancelling: true });
    expect(html).toContain('disabled=""');
    expect(html).toContain(ru.jobs.cancelling);
  });
  it("refreshes a terminal conflict visibly, and retains API errors", () => {
    const html = render("COMPLETED", { error: new ApiError(409, { status: 409, title: "Job already finished" }) });
    expect(html).toContain(apiErrorCopy({ status: 409, title: "Job already finished" }, "ru"));
    expect(html).toContain(ru.jobs.cancelConflict);
    expect(html).not.toContain(ru.jobs.cancel + "</button>");
  });
  it("offers an explicit polling retry during a requested cancellation", () => {
    const html = render("PROCESSING", { pollError: new Error("offline"), retry: () => {} }, true);
    expect(html).toContain(apiErrorCopy(undefined, "ru"));
    expect(html).toContain(ru.common.retry);
    expect(html).toContain(ru.jobs.cancelRequested);
  });
  it("links partial extraction to the analyzer and hides redundant links inside it", () => {
    expect(render("PARTIALLY_COMPLETED")).toContain('/analyzer?document=doc%2Fa');
    expect(render("PARTIALLY_COMPLETED", { showAnalyzerLink: false })).not.toContain('/analyzer?');
  });
  it("never claims successful cancellation after an uncertain network response", () => {
    const html = render("PROCESSING", { error: new Error("offline") });
    expect(html).toContain(ru.jobs.cancelUncertain);
    expect(html).not.toContain(ru.jobs.cancelRequested);
  });
});

import { LocalePreview } from "./i18n-provider";
import { dictionaries } from "@/lib/locale-store";
import { JobStages, JobCoverageReasons } from "./job-progress";

describe.each(["ru", "kk"] as const)("%s recorded processing stages", (locale) => {
  const t = dictionaries[locale];
  const job: Job = {
    id: "job", document_id: "doc", scope: "document", kind: "process", status: "PARTIALLY_COMPLETED",
    cancel_requested: false, attempts: 2, error: null, stage_timings: { ocr: 0, text: 12 }, latest_attempt_no: 2,
    stages: [
      { stage: "text", status: "succeeded", duration_ms: 12, error_code: null },
      { stage: "ocr", status: "failed", duration_ms: 0, error_code: "stage_failed" },
      { stage: "llm", status: "skipped", duration_ms: null, error_code: null },
    ], created_at: "2026-11-05T00:00:00Z", finished_at: "2026-11-05T00:01:00Z",
  };
  function stages(value: Job) {
    return renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(JobStages, { job: value })));
  }
  it("identifies the partial job's failing OCR stage using recorded status, including a zero timing", () => {
    const html = stages(job);
    expect(html).toContain(t.jobStages.stageNames.ocr);
    expect(html).toContain(t.jobStages.stageStatuses.failed);
    expect(html).toContain(t.jobStages.stageStatuses.succeeded);
    expect(html).toContain(t.jobStages.stageStatuses.skipped);
    expect(html).toContain(`${t.jobStages.stageAttempt} 2`);
    expect(html).toContain(t.jobStages.stageFailure);
    expect(html).toContain("0 мс");
    expect(html).toContain('open=""');
  });
  it("does not infer stage success from timings or a terminal overall status", () => {
    const html = stages({ ...job, stages: undefined, status: "COMPLETED" });
    expect(html).toContain(t.jobStages.stagesUnknown);
    expect(html).not.toContain(t.jobStages.stageNames.ocr);
    expect(html).not.toContain(t.jobStages.stageStatuses.succeeded);
  });
  it("does not invent a current stage while a fresh attempt is still running", () => {
    const html = stages({ ...job, stages: [], latest_attempt_no: 3, status: "PROCESSING" });
    expect(html).toContain(t.jobStages.stagesPending);
    expect(html).not.toContain(t.jobStages.stageStatuses.failed);
    expect(html).not.toContain(t.jobStages.stageStatuses.succeeded);
  });
  it("uses safe fallback labels for unrecognized stage/status values", () => {
    const html = stages({ ...job, stages: [{ stage: "private-exception", status: "secret-native-error" as "failed", duration_ms: -1, error_code: null }] });
    expect(html).toContain(t.jobStages.stageStatuses.unknown);
    expect(html).not.toMatch(/private-exception|secret-native-error|-1 мс/);
  });
});


describe.each(["ru", "kk"] as const)("%s coverage reasons", (locale) => {
  const t = dictionaries[locale];
  function coverage(status: Job["status"], stages?: Job["stages"]) {
    return renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(JobCoverageReasons, { job: { status, stages } as Job })));
  }
  it("shows deduplicated exact recorded reasons, including skipped stages", () => {
    const html = coverage("PARTIALLY_COMPLETED", [
      { stage: "tables", status: "failed", error_code: "table_page_cap", duration_ms: 0 },
      { stage: "tables", status: "failed", error_code: "table_page_cap", duration_ms: 0 },
      { stage: "tables", status: "skipped", error_code: "scanned_table_unsupported", duration_ms: null },
    ]);
    expect(html.split(t.jobStages.coverageReasons.table_page_cap)).toHaveLength(2);
    expect(html).toContain(t.jobStages.coverageReasons.scanned_table_unsupported);
    expect(html).not.toContain("table_page_cap");
    expect(html).not.toContain(t.jobStages.coverageUnknown);
  });
  it.each([undefined, [], [{ stage: "tables", status: "failed", error_code: "stage_failed", duration_ms: null }]] as const)("does not guess reasons from old API responses %j", (stages) => {
    expect(coverage("PARTIALLY_COMPLETED", stages ? [...stages] : undefined)).toContain(t.jobStages.coverageUnknown);
  });
  it("never exposes raw native/provider errors or infers missing coverage from a succeeded stage", () => {
    const html = coverage("PARTIALLY_COMPLETED", [
      { stage: "tables", status: "failed", error_code: "private exception table_page_cap secret", duration_ms: 10 },
      { stage: "tables", status: "succeeded", error_code: "table_page_cap", duration_ms: 10 },
    ]);
    expect(html).toContain(t.jobStages.coverageUnknown);
    expect(html).not.toContain("secret");
    expect(html).not.toContain(t.jobStages.coverageReasons.table_page_cap);
    expect(coverage("COMPLETED")).toBe("");
  });
});
