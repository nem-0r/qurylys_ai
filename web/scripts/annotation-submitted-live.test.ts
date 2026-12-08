// @vitest-environment jsdom
/** Synthetic submitted-label checks through the real BFF; optional no-op draft POST. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { AnnotationForm, TaskDetail } from "../src/lib/api/annotation-types";
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: ({ sourcePage, sourceBbox, onPick }: { sourcePage?: number; sourceBbox?: readonly number[]; onPick?: unknown }) => createElement("div", { "data-pdf-page": sourcePage, "data-pdf-bbox": JSON.stringify(sourceBbox), "data-pdf-picking": String(!!onPick) }, "Synthetic PDF") }));
const state: { project_id: string; document_id: string; tasks: { task_id: string }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each((["ru", "kk"] as const).flatMap((locale) => [false, true].map((responseCheck) => ({ locale, responseCheck }))))("honors submitted labels with real BFF ($locale, responseCheck=$responseCheck)", async ({ locale, responseCheck }) => {
  const response = await nativeFetch(`${base}/api/v1/eval/tasks/${state.tasks[0].task_id}`);
  expect(response.status).toBe(200);
  const task: TaskDetail = await response.json();
  expect(task.project_id).toBe(state.project_id);
  expect(task.name.startsWith("Synthetic ")).toBe(true);
  const doc = task.documents.find((doc) => doc.document_id === state.document_id)!;
  const assignment = doc.assignments.find((assignment) => assignment.role === "A")!;
  expect(assignment.annotator.startsWith("Synthetic")).toBe(true);
  let form: AnnotationForm | undefined;
  let posted = false;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    if (responseCheck && path.endsWith("/labels")) {
      expect(init?.method).toBe("POST");
      expect(JSON.parse(String(init?.body))).toEqual({ annotator: assignment.annotator, role: "A", labels: [], submit: false });
      const response = await nativeFetch(`${base}${path}`, { ...init, headers: { "Content-Type": "application/json", Origin: base } });
      expect(response.status).toBe(201);
      expect(await response.clone().json()).toEqual({ saved: [], submitted: true });
      posted = true;
      return response;
    }
    expect(path.startsWith(`/api/v1/eval/tasks/${task.id}/documents/${doc.document_id}/form?`) || path === `/api/v1/documents/${doc.document_id}`).toBe(true);
    expect(init?.method ?? "GET").toBe("GET");
    if (posted && path.includes("/form?")) return Response.json({ status: 503, title: "Synthetic read failure" }, { status: 503 });
    const response = await nativeFetch(`${base}${path}`, init);
    expect(response.status).toBe(200);
    if (path.includes("/form?")) form = await response.clone().json();
    return response;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const copy = annotationCopy(locale);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: doc.document_id, annotator: assignment.annotator, role: "A" })))));
    for (let i = 0; i < 100 && !host.querySelector("fieldset"); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(form?.submitted).toBe(true);
    const evidence = form!.labels.filter((label) => label.evidence);
    expect(evidence.length).toBeGreaterThan(0);
    const links = [...host.querySelectorAll<HTMLButtonElement>("button")].filter((button) => button.title === copy.evidenceGo && !button.matches(":disabled"));
    expect(links).toHaveLength(evidence.length);
    await act(async () => links[0].focus());
    expect(document.activeElement).toBe(links[0]);
    await act(async () => links[0].click());
    expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe(String(evidence[0].evidence!.page_no));
    expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-bbox")).toBe(evidence[0].evidence!.bbox ? JSON.stringify(evidence[0].evidence!.bbox) : null);
    expect(host.querySelector("fieldset")?.disabled).toBe(true);
    expect(host.querySelector("[data-pdf-picking]")?.getAttribute("data-pdf-picking")).toBe("false");
    expect(host.textContent).not.toContain(copy.saveDraft);
    // Simulate an older editable tab cache, then read the real submitted snapshot.
    // The local draft exists only in this DOM; the response check sends an empty no-op draft.
    const formKey = ["annotation-form", task.id, doc.document_id, assignment.annotator, "A"];
    await act(async () => {
      client.setQueryData<AnnotationForm>(formKey, (current) => current ? { ...current, submitted: false, labels: [] } : current);
    });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    const field = evidence[0].field_name;
    const input = host.querySelector<HTMLInputElement>(`[data-unit="${field}|"]`)!;
    expect(input.matches(":disabled")).toBe(false);
    expect(host.querySelector("[data-pdf-picking]")?.getAttribute("data-pdf-picking")).toBe("true");
    if (responseCheck) {
      const save = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.saveDraft)!;
      await act(async () => save.click());
      for (let i = 0; i < 100 && (!posted || !host.textContent?.includes(copy.formRefreshFailed)); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
      expect(posted).toBe(true);
      expect(input.matches(":disabled")).toBe(true);
      expect(host.textContent).toContain(copy.alreadySubmitted);
      expect(host.textContent).toContain(copy.formRefreshFailed);
      expect(host.querySelector(".ann-form")?.textContent).not.toContain(copy.draftSaved);
      expect(host.textContent).not.toContain(copy.saveDraft);
      expect(host.querySelector("[data-pdf-picking]")?.getAttribute("data-pdf-picking")).toBe("false");
      const check = await nativeFetch(`${base}/api/v1/eval/tasks/${task.id}/documents/${doc.document_id}/form?annotator=${encodeURIComponent(assignment.annotator)}&role=A`);
      expect(check.status).toBe(200);
      expect(await check.json()).toEqual(form);
      return;
    }
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "UNSAVED-LOCAL-SYNTHETIC");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(input.value).toBe("UNSAVED-LOCAL-SYNTHETIC");
    await act(async () => { await client.refetchQueries({ queryKey: formKey }); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(host.querySelector<HTMLInputElement>(`[data-unit="${field}|"]`)!.value).toBe(evidence[0].raw_value);
    expect(host.querySelector("fieldset")?.disabled).toBe(true);
    expect(host.querySelector("[data-pdf-picking]")?.getAttribute("data-pdf-picking")).toBe("false");
    const savedSources = [...host.querySelectorAll<HTMLButtonElement>("button")].filter((button) => button.title === copy.evidenceGo && !button.matches(":disabled"));
    expect(savedSources).toHaveLength(evidence.length);
    await act(async () => savedSources[0].click());
    expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe(String(evidence[0].evidence!.page_no));
    expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-bbox")).toBe(evidence[0].evidence!.bbox ? JSON.stringify(evidence[0].evidence!.bbox) : null);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
