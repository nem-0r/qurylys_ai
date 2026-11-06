// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { researchApi } from "@/lib/api/research";
import type { ResearchCall } from "@/lib/api/research-types";
import { CallsInspector } from "./research-page";

it("loads raw output only after opening the selected call", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let call = { id: "call-a", condition: "RU_STANDARD", status: "started", outcome: null, order_position: 1, repetition_index: 0, sample_ref: "synthetic", attempts: 1, failure_kind: null, finish_reason: null, error: null, raw_text: null } as ResearchCall;
  const calls = vi.spyOn(researchApi, "calls").mockImplementation(async (_id, options) => ({ items: [{ ...call, raw_text: options?.include_raw ? (call.status === "terminal" ? "Final synthetic raw model output" : "Synthetic raw model output") : null }], next_cursor: null }));
  vi.spyOn(researchApi, "allCalls").mockResolvedValue([call]);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); };
  // Poll instead of relying on a fixed delay: under CPU load async query work can take longer.
  const until = async (check: () => boolean, timeout = 3000) => {
    const start = Date.now();
    while (!check() && Date.now() - start < timeout) await flush();
  };
  try {
    await act(async () => root.render(createElement(QueryClientProvider, { client }, createElement(CallsInspector, { id: "run-a", live: false, repetitions: 1 })))); await flush();
    expect(calls).toHaveBeenCalledExactlyOnceWith("run-a", { cursor: null, include_raw: false, limit: 50 });
    expect(document.body.textContent).not.toContain("Synthetic raw model output");
    await act(async () => host.querySelector<HTMLButtonElement>(".research-call-row button")!.click());
    await until(() => (document.querySelector('[role="dialog"]')?.textContent ?? "").includes("Synthetic raw model output"));
    expect(calls.mock.calls.filter(([, options]) => options?.include_raw)).toHaveLength(1);
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain("Synthetic raw model output");
    call = { ...call, status: "terminal", outcome: "ok" };
    await act(async () => { client.setQueryData(["research-calls", "run-a"], { pages: [{ items: [call], next_cursor: null }], pageParams: [null] }); });
    await until(() => (document.querySelector('[role="dialog"]')?.textContent ?? "").includes("Final synthetic raw model output"));
    expect(calls.mock.calls.filter(([, options]) => options?.include_raw)).toHaveLength(2);
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain("Final synthetic raw model output");
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); }
});
