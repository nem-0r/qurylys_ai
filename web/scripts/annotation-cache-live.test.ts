// @vitest-environment jsdom
/** Synthetic local BFF publication; source DOM/cache acceptance, not native browser. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { AnnotationMetrics } from "../src/components/annotation-metrics";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationApi } from "../src/lib/api/annotation";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { AnnotationForm, TaskDetail } from "../src/lib/api/annotation-types";
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: () => createElement("div", null, "Synthetic PDF placeholder") }));
const state = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(body === undefined ? 200 : 201);
  return response.json();
}
it.each(["ru", "kk"] as const)("refreshes live agreement and cached progress after real synthetic publication (%s)", async (locale) => {
  const project = await request(`/projects/${state.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic cache acceptance ${locale}`, project_id: state.project_id, document_ids: [state.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
  for (const role of ["A", "B"]) await request(`/eval/tasks/${task.id}/assignments`, { document_id: state.document_id, annotator: `Synthetic-Cache-${role}`, role });
  const path = `/eval/tasks/${task.id}/documents/${state.document_id}`;
  const form: AnnotationForm = await request(`${path}/form?annotator=Synthetic-Cache-A&role=A`);
  await request(`${path}/labels`, { annotator: "Synthetic-Cache-A", role: "A", submit: true, labels: form.fields.map((field) => ({ field_name: field.name, flag: "not_present" })) });
  const detail: TaskDetail = await request(`/eval/tasks/${task.id}`);
  const agreement = await request(`/eval/tasks/${task.id}/agreement`);
  expect(agreement.docs_with_both).toBe(0);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let posts = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path.startsWith(`/api/v1/eval/tasks/${task.id}/`) || path === `/api/v1/documents/${state.document_id}` || path === "/api/v1/eval/tasks").toBe(true);
    if (init?.method === "POST") { expect(path.endsWith("/labels")).toBe(true); posts++; }
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    expect(response.status).toBe(init?.method === "POST" ? 201 : 200);
    return response;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-tasks"], [detail]);
  client.setQueryData(["annotation-agreement", task.id], agreement);
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const copy = annotationCopy(locale);
  const flush = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement("div", null,
      createElement(AnnotationWorkspace, { taskId: task.id, documentId: state.document_id, annotator: "Synthetic-Cache-B", role: "B" }),
      createElement(AnnotationMetrics, { task: detail }))))));
    for (let i = 0; i < 100 && !host.querySelector("[data-unit]"); i++) await flush();
    for (const field of form.fields) await act(async () => host.querySelector(`[data-unit="${field.name}|"]`)!.parentElement!.querySelector<HTMLButtonElement>("button[aria-pressed]")!.click());
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.submit)!.click());
    for (let i = 0; i < 100 && !host.querySelector("#ann-agreement-title")!.closest("section")!.textContent?.includes("100"); i++) await flush();
    expect(client.getQueryData<{ docs_with_both: number }>(["annotation-agreement", task.id])?.docs_with_both).toBe(1);
    expect(host.querySelector("#ann-agreement-title")!.closest("section")!.textContent).toContain("100");
    expect(host.querySelector("#ann-agreement-title")!.closest("section")!.textContent).not.toContain("not_present_decision");
    const tasks = await client.fetchQuery({ queryKey: ["annotation-tasks"], queryFn: () => annotationApi.tasks() });
    expect(tasks.find((row) => row.id === task.id)?.progress).toMatchObject({ labelled_by_A: 1, labelled_by_B: 1, resolved: 1, disputed: 0 });
    const stored: AnnotationForm = await request(`${path}/form?annotator=Synthetic-Cache-B&role=B`);
    expect(stored.submitted).toBe(true); expect(stored.labels).toHaveLength(7);
    expect(posts).toBe(1);
    expect(await request(`/eval/tasks/${task.id}/scores`)).toEqual([]);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
