// @vitest-environment jsdom
/** Synthetic-only workspace transport check; PDF navigation/paint are simulated. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { AnnotationForm, LabelsSaved } from "../src/lib/api/annotation-types";
vi.mock("./../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("./../src/components/pdf-viewer", () => ({
  PdfViewer: ({ onPick }: { onPick: (pick: unknown) => void }) => createElement("button", { type: "button", id: "synthetic-pick", onClick: () => onPick({ page: 1, bbox: [10, 20, 80, 50], pageWidth: 595, pageHeight: 842 }) }, "Synthetic PDF selection"),
}));
const state: { project_id: string; document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const url = new URL(base);
if (url.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(url.hostname) || ["8000", "8001"].includes(url.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(body === undefined ? 200 : 201);
  return response.json();
}
it.each(["ru", "kk"] as const)("saves a stable workspace source and unlocks draft inputs via real BFF in %s", async (locale) => {
  const project = await request(`/projects/${state.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic workspace ${locale}`, project_id: state.project_id, document_ids: [state.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
  const annotator = "Synthetic-Workspace";
  await request(`/eval/tasks/${task.id}/assignments`, { document_id: state.document_id, annotator, role: "A" });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let written: LabelsSaved | undefined;
  let failFormRead = false;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === `/api/v1/documents/${state.document_id}` || path.startsWith(`/api/v1/eval/tasks/${task.id}/documents/${state.document_id}/`)).toBe(true);
    if (failFormRead && path.includes("/form?")) return Response.json({ status: 503, title: "Synthetic transport interruption" }, { status: 503 });
    if (init?.method === "POST") await gate;
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    if (init?.method === "POST") { expect(response.status).toBe(201); written = await response.clone().json(); }
    return response;
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const copy = annotationCopy(locale);
  const settle = async () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: state.document_id, annotator, role: "A" })))));
    for (let i = 0; i < 100 && !host.querySelector('[data-unit="customer|"]'); i++) await settle();
    const field = host.querySelector<HTMLInputElement>('[data-unit="customer|"]')!;
    await act(async () => {
      field.focus();
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, 'ТОО «Синтетика»');
      field.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => host.querySelector<HTMLButtonElement>("#synthetic-pick")!.click());
    const save = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.saveDraft)!;
    await act(async () => save.click()); await settle();
    expect(field.matches(":disabled")).toBe(true);
    expect(host.querySelector('[name="evidence-text"]')!.matches(":disabled")).toBe(true);
    await act(async () => { release(); });
    for (let i = 0; i < 100 && (!written || field.matches(":disabled")); i++) await settle();
    expect(written?.saved[0].evidence).toEqual({ page_no: 1, bbox: [10, 20, 80, 50], text: null });
    expect(field.matches(":disabled")).toBe(false);
    await act(async () => field.focus());
    failFormRead = true;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-form", task.id] }); });
    await settle();
    expect(host.querySelector('[data-unit="customer|"]')).toBe(field);
    expect(field.value).toBe('ТОО «Синтетика»');
    expect(document.activeElement).toBe(field);
    expect(host.textContent).toContain(copy.formRefreshFailed);
    expect(save.disabled).toBe(true);
    failFormRead = false;
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.refresh)!.click());
    for (let i = 0; i < 100 && save.disabled; i++) await settle();
    expect(save.disabled).toBe(false);
    expect(host.querySelector('[data-unit="customer|"]')).toBe(field);
    const form: AnnotationForm = await request(`/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`);
    expect(form.system).toBeNull();
    expect(form.submitted).toBe(false);
    expect(form.labels[0].evidence).toEqual(written!.saved[0].evidence);
  } finally {
    release();
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
