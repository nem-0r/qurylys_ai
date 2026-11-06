import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
beforeEach(() => vi.resetModules());
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe("live cancellation transport", () => {
  it("requests LLM fallback only when explicitly selected", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({ id: "job", status: "QUEUED" })));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    await api.reprocess("doc/a"); await api.reprocess("doc/a", ["rule", "llm"]);
    expect(fetch.mock.calls.map((call) => JSON.parse(call[1].body).methods)).toEqual([["rule"], ["rule", "llm"]]);
    expect(fetch.mock.calls[1][0]).toBe("/api/v1/documents/doc%2Fa/reprocess");
  });
  it("POSTs to the encoded real job endpoint with server-side authentication", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001");
    vi.stubEnv("QURYLYS_API_TOKEN", "synthetic-token");
    const response = { id: "job/a", status: "PROCESSING", cancel_requested: true };
    const fetch = vi.fn().mockResolvedValue(Response.json(response));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    expect(await api.cancelJob("job/a")).toEqual(response);
    expect(fetch).toHaveBeenCalledExactlyOnceWith("/api/v1/jobs/job%2Fa/cancel", expect.objectContaining({ method: "POST", redirect: "error" }));
    expect(new Headers(fetch.mock.calls[0][1].headers).get("Authorization")).toBeNull();
  });
  it("preserves terminal conflicts rather than substituting cancelled data", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ title: "Job already finished", detail: "Job is COMPLETED" }, { status: 409 })));
    const { api } = await import("./client");
    await expect(api.cancelJob("job")).rejects.toMatchObject({ status: 409, problem: { detail: "Job is COMPLETED" } });
  });
});

describe("mock cancellation workflow", () => {
  it("cancels only the selected queued job, retains the original, and allows a fresh job", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const uploaded = await api.upload("demo-project", new File(["%PDF-synthetic"], "synthetic.pdf"), "contract");
    try {
      const before = await api.document(uploaded.document_id);
      const cancelled = await api.cancelJob(uploaded.job_id);
      expect(cancelled).toMatchObject({ status: "CANCELLED", cancel_requested: true });
      expect(cancelled.finished_at).not.toBeNull();
      expect(await api.job(uploaded.job_id)).toEqual(cancelled);
      expect(await api.document(uploaded.document_id)).toEqual({ ...before, latest_job: {
        id: cancelled.id, kind: cancelled.kind, status: cancelled.status, finished_at: cancelled.finished_at,
      } });
      expect(await api.fields(uploaded.document_id)).toEqual([]);
      const demoJob = (await api.jobs("demo-contract"))[0];
      await expect(api.cancelJob(demoJob.id)).rejects.toMatchObject({ status: 409 });
      await expect(api.cancelJob(uploaded.job_id)).rejects.toMatchObject({ status: 409 });
      await expect(api.cancelJob("missing")).rejects.toMatchObject({ status: 404 });
      const next = await api.reprocess(uploaded.document_id);
      expect(next.id).not.toBe(cancelled.id);
      expect(next.status).toBe("QUEUED");
      expect((await api.jobs(uploaded.document_id)).map((j) => j.status)).toEqual(["QUEUED", "CANCELLED"]);
      expect(fetch).not.toHaveBeenCalled();
    } finally {
      URL.revokeObjectURL((await api.document(uploaded.document_id)).file_url!);
    }
  });
});
