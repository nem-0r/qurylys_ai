// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { api } from "./client";
import type { DocumentRecord, Job } from "./types";
import { useJob, useProjectJob } from "./polling";
import { JobStages } from "@/components/job-progress";

it("shares recorded stages between upload receipt and row panel when the aggregate completes", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const initial = { id: "job-a", document_id: "doc-a", status: "QUEUED", stages: [] } as unknown as Job;
  const completed = { ...initial, status: "COMPLETED", latest_attempt_no: 1, stages: ["extract", "rules", "llm", "index"].map((stage) => ({ stage, status: "succeeded", duration_ms: 100, error_code: null })) } as Job;
  const fetchJob = vi.spyOn(api, "job").mockResolvedValue(completed);
  const host = document.createElement("div");
  const root = createRoot(host);
  function Receipt() {
    const query = useJob(initial.id, initial, "project-a");
    return createElement("section", { className: "receipt" }, createElement(JobStages, { job: query.data! }));
  }
  function Row() {
    const query = useProjectJob({ id: initial.id, kind: completed.kind, status: "COMPLETED", finished_at: null });
    return query.data ? createElement("section", { className: "row" }, createElement(JobStages, { job: query.data })) : null;
  }
  try {
    client.setQueryData(["documents", "project-a"], [{ id: "doc-a", latest_job: { id: initial.id, status: "QUEUED" } }] as DocumentRecord[]);
    fetchJob.mockResolvedValueOnce(initial);
    await act(async () => root.render(createElement(QueryClientProvider, { client }, createElement(Receipt))));
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    await act(async () => {
      client.setQueryData(["documents", "project-a"], [{ id: "doc-a", latest_job: { id: initial.id, status: "COMPLETED" } }] as DocumentRecord[]);
      root.render(createElement(QueryClientProvider, { client }, createElement(Receipt), createElement(Row)));
    });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    expect(host.querySelectorAll(".receipt li")).toHaveLength(4);
    expect(host.querySelector(".receipt")?.textContent).toBe(host.querySelector(".row")?.textContent);
    expect(fetchJob.mock.calls).toEqual([[initial.id], [initial.id]]);
  } finally {
    await act(async () => root.unmount());
    client.clear(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
