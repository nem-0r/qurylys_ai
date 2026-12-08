// @vitest-environment jsdom
/** Existing synthetic BoQ, GET only. Source navigation is inspected; PDF paint is simulated. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { AnnotationForm, TaskDetail, AnnotationTask } from "../src/lib/api/annotation-types";
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: ({ sourcePage, selectionKey }: { sourcePage?: number; selectionKey?: number }) => createElement("div", { "data-page": sourcePage, "data-selection": selectionKey }) }));
const state = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function get(path: string) {
  const response = await nativeFetch(`${base}/api/v1${path}`);
  expect(response.status).toBe(200);
  return response.json();
}
it.each(["ru", "kk"] as const)("opens and revisits the actual synthetic BoQ sample (%s)", async (locale) => {
  const tasks: AnnotationTask[] = await get(`/eval/tasks?project_id=${state.project_id}`);
  let task: TaskDetail | undefined;
  for (const candidate of tasks.filter((task) => task.schema === "boq_v1")) {
    const detail: TaskDetail = await get(`/eval/tasks/${candidate.id}`);
    if (detail.documents.some((doc) => doc.document_id === state.boq_document_id && doc.assignments.length)) { task = detail; break; }
  }
  expect(task?.name.startsWith("Synthetic ")).toBe(true);
  const doc = task!.documents.find((doc) => doc.document_id === state.boq_document_id)!;
  const assignment = doc.assignments[0];
  expect(assignment.annotator.startsWith("Synthetic")).toBe(true);
  const form: AnnotationForm = await get(`/eval/tasks/${task!.id}/documents/${doc.document_id}/form?annotator=${encodeURIComponent(assignment.annotator)}&role=${assignment.role}`);
  expect(form.mode).toBe("blind"); expect(form.system).toBeNull(); expect(form.sampled_pages!.length).toBeGreaterThan(0);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-form", task!.id, doc.document_id, assignment.annotator, assignment.role], form);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    expect(init?.method ?? "GET").toBe("GET");
    expect(String(input)).toBe(`/api/v1/documents/${doc.document_id}`);
    return nativeFetch(`${base}${String(input)}`, init);
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task!.id, documentId: doc.document_id, annotator: assignment.annotator, role: assignment.role })))));
    expect(Number(host.querySelector("[data-page]")?.getAttribute("data-page"))).toBe(form.sampled_pages![0]);
    const group = host.querySelector(`[role="group"][aria-label="${annotationCopy(locale).sampledPages}"]`)!;
    const buttons = [...group.querySelectorAll<HTMLButtonElement>("button")];
    expect(buttons).toHaveLength(form.sampled_pages!.length);
    for (const [index, button] of buttons.entries()) {
      await act(async () => { button.focus(); button.click(); });
      expect(document.activeElement).toBe(button);
      expect(Number(host.querySelector("[data-page]")?.getAttribute("data-page"))).toBe(form.sampled_pages![index]);
    }
    const key = Number(host.querySelector("[data-selection]")?.getAttribute("data-selection"));
    await act(async () => buttons[0].click());
    expect(Number(host.querySelector("[data-selection]")?.getAttribute("data-selection"))).toBeGreaterThan(key);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
