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
    expect(html).toContain("Job already finished");
    expect(html).toContain(ru.jobs.cancelConflict);
    expect(html).not.toContain(ru.jobs.cancel + "</button>");
  });
  it("offers an explicit polling retry during a requested cancellation", () => {
    const html = render("PROCESSING", { pollError: new Error("offline"), retry: () => {} }, true);
    expect(html).toContain("offline");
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
