import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api/client";
import { JOB_STATUSES, type DocumentRecord, type Job } from "./api/types";
import { cacheJob, canCancelJob, cancelDocumentJob } from "./jobs";

const job: Job = {
  id: "job", document_id: "doc", scope: "document", kind: "process", status: "QUEUED",
  cancel_requested: false, attempts: 0, error: null, stage_timings: null,
  created_at: "2026-01-01T00:00:00Z", finished_at: null,
};
afterEach(() => vi.restoreAllMocks());

describe("document job cancellation", () => {
  it.each(JOB_STATUSES)("offers cancellation only for active %s without an existing request", (status) => {
    expect(canCancelJob({ ...job, status })).toBe(["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(status));
    expect(canCancelJob({ ...job, status, cancel_requested: true })).toBe(false);
  });

  it("keeps a processing cancellation as PROCESSING and does not invent completion", async () => {
    const client = new QueryClient();
    const waiting = { ...job, status: "PROCESSING" as const, cancel_requested: true };
    vi.spyOn(api, "cancelJob").mockResolvedValue(waiting);
    client.setQueryData(["jobs", "doc"], [job]);
    client.setQueryData(["fields", "doc"], [{ current_value: "100.01" }]);
    expect(await cancelDocumentJob(client, job)).toEqual(waiting);
    expect(client.getQueryData(["job", "job"])).toEqual(waiting);
    expect(client.getQueryData(["jobs", "doc"])).toEqual([waiting]);
    expect(client.getQueryData(["fields", "doc"])).toEqual([{ current_value: "100.01" }]);
    expect(client.getQueryState(["fields", "doc"])?.isInvalidated).toBe(true);
    expect(api.cancelJob).toHaveBeenCalledExactlyOnceWith("job");
    client.clear();
  });

  it("discards an older in-flight poll before caching the server's cancellation response", async () => {
    const client = new QueryClient();
    let finish!: (value: Job) => void;
    const oldPoll = client.fetchQuery({ queryKey: ["job", job.id], queryFn: () => new Promise<Job>((resolve) => { finish = resolve; }) }).catch(() => undefined);
    const cancelled = { ...job, status: "CANCELLED" as const, cancel_requested: true };
    vi.spyOn(api, "cancelJob").mockResolvedValue(cancelled);
    await cancelDocumentJob(client, job);
    finish(job);
    await oldPoll;
    expect(client.getQueryData(["job", job.id])).toEqual(cancelled);
    client.clear();
  });

  it.each([409, 503])("refreshes authoritative state after HTTP %s without replaying cancellation", async (status) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    const completed = { ...job, status: "COMPLETED" as const };
    const error = new ApiError(status, { status, title: "Cancellation failed" });
    vi.spyOn(api, "cancelJob").mockRejectedValue(error);
    client.setQueryData(["job", job.id], job);
    client.setQueryData(["jobs", "doc"], [job]);
    const current = vi.fn().mockResolvedValue(completed);
    const list = vi.fn().mockResolvedValue([completed]);
    const stopJob = new QueryObserver(client, { queryKey: ["job", job.id], queryFn: current }).subscribe(() => {});
    const stopList = new QueryObserver(client, { queryKey: ["jobs", "doc"], queryFn: list }).subscribe(() => {});
    await expect(cancelDocumentJob(client, job)).rejects.toBe(error);
    expect(client.getQueryData(["job", job.id])).toEqual(completed);
    expect(client.getQueryData(["jobs", "doc"])).toEqual([completed]);
    expect(api.cancelJob).toHaveBeenCalledTimes(1);
    stopJob(); stopList(); client.clear();
  });

  it("reprocessing selects the new server job and replaces its duplicate without losing history", async () => {
    const client = new QueryClient();
    const next = { ...job, id: "next" };
    client.setQueryData(["jobs", "doc"], [job]);
    await cacheJob(client, next, true);
    await cacheJob(client, next, true);
    expect(client.getQueryData(["jobs", "doc"])).toEqual([next, job]);
    expect(client.getQueryData(["job", "next"])).toEqual(next);
    client.clear();
  });

  it("updates the project aggregate after reprocessing without rewriting a different or legacy document", async () => {
    const client = new QueryClient();
    client.setQueryData(["documents", "project"], [{ id: "doc", latest_job: job }, { id: "legacy" }, { id: "other", latest_job: null }]);
    await cacheJob(client, { ...job, id: "next" }, true);
    const documents = client.getQueryData<DocumentRecord[]>(["documents", "project"])!;
    expect(documents[0].latest_job?.id).toBe("next");
    expect(documents[1]).not.toHaveProperty("latest_job");
    expect(documents[2].latest_job).toBeNull();
    expect(client.getQueryState(["documents", "project"])?.isInvalidated).toBe(true);
    client.clear();
  });

  it("does not replace a newer aggregate job when an older receipt completes", async () => {
    const client = new QueryClient();
    client.setQueryData(["documents", "project"], [{ id: "doc", latest_job: { ...job, id: "newer" } }]);
    await cacheJob(client, { ...job, status: "CANCELLED" });
    expect(client.getQueryData<DocumentRecord[]>(["documents", "project"])![0].latest_job?.id).toBe("newer");
    client.clear();
  });
});
