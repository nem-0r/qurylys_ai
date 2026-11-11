// @vitest-environment jsdom
/** Synthetic BoQ draft transport; PDF paint and pointer selection are simulated. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { AnnotationForm } from "../src/lib/api/annotation-types";
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({
  PdfViewer: ({ onPick }: { onPick: (pick: unknown) => void }) => createElement("button", { type: "button", id: "synthetic-pick", onClick: () => onPick({ page: 1, bbox: [10, 20, 80, 50], pageWidth: 595, pageHeight: 842 }) }, "Synthetic selection"),
}));
const fixture: { project_id: string; boq_document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(body === undefined ? 200 : 201);
  return response.json();
}
const documentId = fixture.boq_document_id;
if (!documentId) throw new Error("Run node scripts/annotation-boq-setup.mjs first");
it.each(["ru", "kk"] as const)("never saves a deleted row's source onto a reused BoQ key (%s)", async (locale) => {
  const project = await request(`/projects/${fixture.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic BoQ deletion ${locale} ${Date.now()}`, project_id: fixture.project_id, document_ids: [documentId], schema: "boq_v1", mode: "blind", guideline_version: "ag-1" });
  const annotator = "Synthetic-BoQ";
  await request(`/eval/tasks/${task.id}/assignments`, { document_id: documentId, annotator, role: "A" });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === `/api/v1/documents/${documentId}` || path.startsWith(`/api/v1/eval/tasks/${task.id}/documents/${documentId}/`)).toBe(true);
    return nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const copy = annotationCopy(locale);
  async function until(check: () => boolean) {
    for (let attempt = 0; attempt < 100 && !check(); attempt++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(check()).toBe(true);
  }
  const button = (text: string) => [...host.querySelectorAll<HTMLButtonElement>("button")].find((el) => el.textContent === text)!;
  const click = async (el: HTMLElement) => act(async () => el.click());
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId, annotator, role: "A" })))));
    await until(() => !!button(copy.addLine));
    await click(button(copy.addLine));
    await until(() => !!host.querySelector('[data-unit="item_code|p1:r1"]'));
    expect(document.activeElement).toBe(host.querySelector('[data-unit="item_code|p1:r1"]'));
    await click(host.querySelector<HTMLButtonElement>("#synthetic-pick")!);
    await click(host.querySelector<HTMLButtonElement>(`[aria-label="${copy.removeLine} p1:r1"]`)!);
    expect(host.querySelector(".ann-evidence")).toBeNull();
    expect(document.activeElement).toBe(button(copy.addLine));
    await click(host.querySelector<HTMLButtonElement>("#synthetic-pick")!);
    expect(host.textContent).toContain(copy.pickNeedsField);
    await click(button(copy.addLine));
    const input = host.querySelector<HTMLInputElement>('[data-unit="item_code|p1:r1"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "SYNTHETIC-REUSED");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await click(button(copy.saveDraft));
    await until(() => host.textContent!.includes(copy.draftSaved) && !input.matches(":disabled"));
    const form: AnnotationForm = await request(`/eval/tasks/${task.id}/documents/${documentId}/form?annotator=${annotator}&role=A`);
    expect(form.system).toBeNull();
    expect(form.submitted).toBe(false);
    expect(form.labels).toHaveLength(2);
    expect(form.labels.every((label) => label.line_key === "p1:r1" && label.evidence === null)).toBe(true);
    expect(form.labels.find((label) => label.field_name === "item_code")?.raw_value).toBe("SYNTHETIC-REUSED");
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
