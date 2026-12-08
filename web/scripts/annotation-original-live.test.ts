// @vitest-environment jsdom
/** GET-only BFF recovery on existing synthetic data; PDF paint is simulated. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { TaskDetail } from "../src/lib/api/annotation-types";
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: () => createElement("div", { "data-testid": "synthetic-pdf", tabIndex: 0 }, "Synthetic PDF") }));
const state: { project_id: string; document_id: string; tasks: { task_id: string }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("recovers original metadata and fences refused snapshots through real BFF (%s)", async (locale) => {
  const taskResponse = await nativeFetch(`${base}/api/v1/eval/tasks/${state.tasks[0].task_id}`);
  expect(taskResponse.status).toBe(200);
  const task: TaskDetail = await taskResponse.json();
  expect(task.project_id).toBe(state.project_id);
  expect(task.name.startsWith("Synthetic ")).toBe(true);
  const doc = task.documents.find((doc) => doc.document_id === state.document_id)!;
  const assignment = doc.assignments.find((assignment) => assignment.role === "A")!;
  expect(assignment.annotator.startsWith("Synthetic")).toBe(true);
  const documentPath = `/api/v1/documents/${state.document_id}`;
  const formPath = `/api/v1/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${encodeURIComponent(assignment.annotator)}&role=A`;
  let metadataStatus = 503, realReads = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect([documentPath, formPath]).toContain(path);
    expect(init?.method ?? "GET").toBe("GET");
    if (path === documentPath && metadataStatus !== 200) return Promise.resolve(Response.json({ status: metadataStatus, title: "Synthetic interruption" }, { status: metadataStatus }));
    realReads++;
    return nativeFetch(`${base}${path}`, init);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const copy = annotationCopy(locale);
  const settle = () => act(async () => { return new Promise<void>((resolve) => setTimeout(resolve, 25)); });
  const field = () => host.querySelector<HTMLInputElement>('[data-unit="contract_number|"]');
  const retry = async () => {
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.refresh)!;
    expect(button).toBeDefined();
    await act(async () => button.click());
    for (let i = 0; i < 100 && client.isFetching(); i++) await settle();
    await settle();
  };
  const refresh = async () => {
    await act(async () => { await client.refetchQueries({ queryKey: ["document", state.document_id] }); });
    await settle();
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: state.document_id, annotator: assignment.annotator, role: "A" })))));
    for (let i = 0; i < 100 && !field(); i++) await settle();
    expect(host.textContent).toContain(copy.pdfFailed);
    expect(host.textContent).not.toContain(copy.loadingDocument);
    const input = field()!;
    metadataStatus = 200;
    await retry();
    expect(field()).toBe(input);
    expect(host.querySelector('[data-testid="synthetic-pdf"]')).not.toBeNull();
    const pdf = host.querySelector<HTMLElement>('[data-testid="synthetic-pdf"]')!;
    await act(async () => pdf.focus());
    metadataStatus = 503;
    await refresh();
    expect(field()).toBe(input);
    expect(document.activeElement).toBe(pdf);
    expect(host.textContent).toContain(copy.documentRefreshFailed);
    metadataStatus = 403;
    await refresh();
    expect(field()).toBeNull();
    expect(host.textContent).not.toContain(doc.filename);
    expect(host.querySelector('[data-testid="synthetic-pdf"]')).toBeNull();
    metadataStatus = 503;
    await refresh();
    expect(field()).toBeNull();
    metadataStatus = 200;
    await retry();
    expect(field()).not.toBeNull();
    expect(host.textContent).toContain(doc.filename);
    expect(realReads).toBeGreaterThanOrEqual(3);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
