// @vitest-environment jsdom
/** Synthetic-only BFF persistence; PDF clicks are simulated, no model/real-corpus work. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { AnnotationForm } from "../src/lib/api/annotation-types";
vi.mock("./../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("./../src/components/pdf-viewer", () => ({
  PdfViewer: ({ onPick }: { onPick: (pick: unknown) => void }) => createElement("div", null,
    ...[10, 100].map((x) => createElement("button", { type: "button", id: `pick-${x}`, key: x, onClick: () => onPick({ page: 1, bbox: [x, 20, x + 50, 60], pageWidth: 595, pageHeight: 842 }) }, `Synthetic selection ${x}`))),
}));
const fixture: { project_id: string; document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(body === undefined ? 200 : 201);
  return response.json();
}
it.each(["ru", "kk"] as const)("persists evidence on the flag/comment unit through the local BFF (%s)", async (locale) => {
  const project = await request(`/projects/${fixture.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic control evidence ${locale}`, project_id: fixture.project_id, document_ids: [fixture.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
  const annotator = "Synthetic-Control";
  await request(`/eval/tasks/${task.id}/assignments`, { document_id: fixture.document_id, annotator, role: "A" });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let saved = false;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === `/api/v1/documents/${fixture.document_id}` || path.startsWith(`/api/v1/eval/tasks/${task.id}/documents/${fixture.document_id}/`)).toBe(true);
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    if (init?.method === "POST") { expect(response.status).toBe(201); saved = true; }
    return response;
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
  const unit = (name: string) => host.querySelector<HTMLInputElement>(`[data-unit="${name}|"]`)!;
  const fill = (el: HTMLInputElement | HTMLTextAreaElement, value: string) => act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  const click = (selector: string) => act(async () => host.querySelector<HTMLButtonElement>(selector)!.click());
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: fixture.document_id, annotator, role: "A" })))));
    for (let i = 0; i < 100 && !unit("customer"); i++) await settle();
    await act(async () => unit("contract_date").focus());
    const backward = new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true });
    await act(async () => { unit("contract_date").dispatchEvent(backward); });
    expect(backward.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(unit("contract_number"));
    expect(saved).toBe(false);
    await fill(unit("customer"), "ТОО Синтетика");
    await fill(unit("currency"), "KZT");
    await act(async () => unit("customer").focus());
    await click("#pick-10");
    const flag = unit("contractor").closest(".ann-field")!.querySelector<HTMLButtonElement>("button[aria-pressed]")!;
    await act(async () => { flag.focus(); flag.click(); });
    await click("#pick-100");
    const comment = host.querySelector<HTMLTextAreaElement>('[name="comment-currency"]')!;
    await act(async () => comment.focus());
    await fill(comment, "Synthetic source comment");
    await click("#pick-100");
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === annotationCopy(locale).saveDraft)!.click());
    for (let i = 0; i < 100 && !saved; i++) await settle();
    expect(saved).toBe(true);
    let form!: AnnotationForm;
    await act(async () => { form = await request(`/eval/tasks/${task.id}/documents/${fixture.document_id}/form?annotator=${annotator}&role=A`); });
    expect(form.system).toBeNull(); expect(form.submitted).toBe(false);
    expect(form.labels).toHaveLength(3);
    const customer = form.labels.find((label) => label.field_name === "customer")!;
    const contractor = form.labels.find((label) => label.field_name === "contractor")!;
    const currency = form.labels.find((label) => label.field_name === "currency")!;
    expect(customer.evidence?.bbox).toEqual([10, 20, 60, 60]);
    expect(contractor.flag).toBe("not_present");
    expect(contractor.evidence?.bbox).toEqual([100, 20, 150, 60]);
    expect(currency.comment).toBe("Synthetic source comment");
    expect(currency.evidence?.bbox).toEqual([100, 20, 150, 60]);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
