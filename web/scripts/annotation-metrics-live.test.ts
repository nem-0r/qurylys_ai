// @vitest-environment jsdom
/** Opt-in real BFF flow. New tasks on the existing synthetic fixture; no human labels or quality claim. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationMetrics } from "../src/components/annotation-metrics";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { ScoreRun, TaskDetail } from "../src/lib/api/annotation-types";
const fixture: { project_id: string; document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: object) {
  const response = await nativeFetch(`${base}/api/v1/eval${path}`, body ? { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  expect(response.status).toBe(body ? 201 : 200);
  return response.json();
}
it.each(["ru", "kk"] as const)("scopes and refreshes stored scores through real local BFF (%s)", async (locale) => {
  const copy = annotationCopy(locale);
  const tasks: TaskDetail[] = [];
  for (let index = 0; index < 2; index++) {
    const task = await request("/tasks", { name: `Synthetic metrics navigation ${locale} ${index} ${Date.now()}`, project_id: fixture.project_id, document_ids: [fixture.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
    tasks.push(await request(`/tasks/${task.id}`));
  }
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(tasks.some((task) => path.startsWith(`/api/v1/eval/tasks/${task.id}/`))).toBe(true);
    return nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const render = async (task: TaskDetail) => act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationMetrics, { task })))));
  async function until(check: () => boolean) {
    for (let attempt = 0; attempt < 100 && !check(); attempt++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(check()).toBe(true);
  }
  try {
    await render(tasks[0]);
    await until(() => host.textContent!.includes(copy.noScores));
    const compute = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.computeMetrics)!;
    await act(async () => compute.click());
    await until(() => !!host.querySelector("[data-score-run]") && !compute.disabled);
    const firstId = host.querySelector("[data-score-run]")!.getAttribute("data-score-run");
    expect(host.querySelector('[data-banner="gold_incomplete"]')).not.toBeNull();
    const initial = client.getQueryData<ScoreRun[]>(["annotation-scores", tasks[0].id])![0];
    expect(Object.values(initial.result.groups).flatMap((group) => Object.values(group.fields)).every((field) => field.n === 0)).toBe(true);
    const second: ScoreRun = await request(`/tasks/${tasks[0].id}/score`, {});
    expect(second.id).not.toBe(firstId);
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", tasks[0].id] }); });
    await until(() => host.querySelector("[data-score-run]")?.getAttribute("data-score-run") === second.id);
    await render(tasks[1]);
    await until(() => host.textContent!.includes(copy.noScores));
    expect(host.querySelector("[data-score-run]")).toBeNull();
    expect(await request(`/tasks/${tasks[1].id}/scores`)).toEqual([]);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
