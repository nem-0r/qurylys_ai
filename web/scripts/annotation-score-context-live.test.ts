// @vitest-environment jsdom
/** GET-only local synthetic score snapshots; source DOM, not browser acceptance. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { annotationApi } from "../src/lib/api/annotation";
import { AnnotationMetrics, ScoreView } from "../src/components/annotation-metrics";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import { formatInterval, formatPercent } from "../src/lib/annotation";
import { formatNumber } from "../src/lib/number-format";
import type { AnnotationTask, ScoreRun, TaskDetail } from "../src/lib/api/annotation-types";
const fixture = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
async function get(path: string) {
  const response = await fetch(`${base}/api/v1/eval${path}`);
  expect(response.status).toBe(200);
  return response.json();
}
it.each(["ru", "kk"] as const)("renders actual stored score scope and accuracy (%s)", async (locale) => {
  const tasks: AnnotationTask[] = await get(`/tasks?project_id=${fixture.project_id}`);
  let run: ScoreRun | undefined;
  for (const task of tasks.filter((task) => task.name.startsWith("Synthetic metrics navigation"))) {
    const scores: ScoreRun[] = await get(`/tasks/${task.id}/scores`);
    run = scores.find((score) => Object.values(score.result.groups).some((group) => Object.keys(group.fields).length));
    if (run) break;
  }
  expect(run).toBeDefined();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(ScoreView, { run: run! }))));
    const copy = annotationCopy(locale);
    const method = run!.method_filter === "rule" ? copy.groupRule : run!.method_filter === "rule+llm" ? copy.groupRuleLlm : run!.method_filter ?? copy.methodAll;
    expect(host.querySelector("[data-score-method]")?.textContent).toContain(method);
    expect(host.querySelector("[data-score-filtered]")?.textContent).toContain(formatNumber(run!.result.docs_filtered_out));
    let checked = 0;
    for (const group of host.querySelectorAll("[data-group]")) {
      const key = group.getAttribute("data-group")!;
      const stored = run!.result.groups[key];
      if (!stored) continue;
      const headers = [...group.querySelectorAll("thead th")].map((cell) => cell.textContent);
      const accuracy = headers.indexOf(copy.colAccuracy);
      const ci = headers.indexOf(`${copy.colAccuracy} · ${copy.colCi}`);
      expect(accuracy).toBeGreaterThan(0); expect(ci).toBeGreaterThan(accuracy);
      const rows = [...group.querySelectorAll("tbody tr")];
      Object.values(stored.fields).forEach((metric, index) => {
        expect(rows[index].children[accuracy].textContent).toBe(formatPercent(metric.accuracy));
        expect(rows[index].children[ci].textContent).toBe(formatInterval(metric.ci95.accuracy));
        checked++;
      });
    }
    expect(checked).toBeGreaterThan(0);
  } finally {
    await act(async () => root.unmount()); host.remove(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("retains a real stored score through an injected read failure without recalculation (%s)", async (locale) => {
  const tasks: AnnotationTask[] = await get(`/tasks?project_id=${fixture.project_id}`);
  let task: TaskDetail | undefined;
  let scores: ScoreRun[] = [];
  for (const candidate of tasks.filter((row) => row.name.startsWith("Synthetic metrics navigation"))) {
    scores = await get(`/tasks/${candidate.id}/scores`);
    if (scores.length) { task = await get(`/tasks/${candidate.id}`); break; }
  }
  expect(task).toBeDefined();
  const nativeFetch = globalThis.fetch;
  let unavailable = true;
  let reads = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    expect(init?.method ?? "GET").toBe("GET");
    const path = String(input);
    expect(path.startsWith(`/api/v1/eval/tasks/${task!.id}/`)).toBe(true);
    if (path.endsWith("/scores")) {
      reads++;
      if (unavailable) return Promise.resolve(Response.json({ status: 503, title: "Injected unavailable read" }, { status: 503 }));
    }
    return nativeFetch(`${base}${path}`, init);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-scores", task!.id], scores);
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  async function until(check: () => boolean) {
    for (let i = 0; i < 100 && !check(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(check()).toBe(true);
  }
  try {
    const copy = annotationCopy(locale);
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationMetrics, { task: task! })))));
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", task!.id] }); });
    await until(() => host.textContent!.includes(copy.scoresRefreshFailed));
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe(scores[0].id);
    unavailable = false;
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.refresh)!.click());
    await until(() => !host.textContent!.includes(copy.scoresRefreshFailed));
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe(scores[0].id);
    expect(reads).toBe(2);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});


it.each(["ru", "kk"] as const)("keeps real snapshots hidden after refused reads and a simulated late calculation (%s)", async (locale) => {
  const tasks: AnnotationTask[] = await get(`/tasks?project_id=${fixture.project_id}`);
  let task: TaskDetail | undefined;
  let scores: ScoreRun[] = [];
  for (const candidate of tasks.filter((row) => row.name.startsWith("Synthetic metrics navigation"))) {
    scores = await get(`/tasks/${candidate.id}/scores`);
    if (scores.length) { task = await get(`/tasks/${candidate.id}`); break; }
  }
  expect(task).toBeDefined();
  const nativeFetch = globalThis.fetch;
  let responseStatus = 200;
  let finish!: (run: ScoreRun) => void;
  // Deliberately simulate the pending write: every real network request is GET.
  vi.spyOn(annotationApi, "score").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    expect(init?.method ?? "GET").toBe("GET");
    const path = String(input);
    expect(path.startsWith(`/api/v1/eval/tasks/${task!.id}/`)).toBe(true);
    if (path.endsWith("/scores") && responseStatus !== 200) {
      return Promise.resolve(Response.json({ status: responseStatus, title: "Injected read refusal/failure" }, { status: responseStatus }));
    }
    return nativeFetch(`${base}${path}`, init);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-scores", task!.id], scores);
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  async function until(check: () => boolean) {
    for (let i = 0; i < 100 && !check(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(check()).toBe(true);
  }
  try {
    const copy = annotationCopy(locale);
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationMetrics, { task: task! })))));
    const compute = () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => [copy.computeMetrics, copy.computing].includes(button.textContent!))!;
    await act(async () => compute().click());
    responseStatus = 403;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", task!.id] }); });
    await until(() => !host.querySelector("[data-score-run]"));
    responseStatus = 503;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", task!.id] }); });
    const updates = client.getQueryState(["annotation-scores", task!.id])!.dataUpdateCount;
    await act(async () => finish(scores[0]));
    await until(() => compute().textContent === copy.computeMetrics);
    expect(host.querySelector("[data-score-run]")).toBeNull();
    expect(compute().disabled).toBe(true);
    expect(client.getQueryState(["annotation-scores", task!.id])!.dataUpdateCount).toBe(updates);
    // Simulate leaving the route and returning with the same retained cache.
    await act(async () => root.render(null));
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationMetrics, { task: task! })))));
    await until(() => !!host.querySelector('[role="alert"]'));
    expect(host.querySelector("[data-score-run]")).toBeNull();
    expect(compute().disabled).toBe(true);
    responseStatus = 200;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", task!.id] }); });
    await until(() => !!host.querySelector("[data-score-run]"));
    expect(compute().disabled).toBe(false);
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe(scores[0].id);
    expect(annotationApi.score).toHaveBeenCalledTimes(1);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
