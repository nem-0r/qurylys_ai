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
  let labelWrites = 0;
  let failFormRead = false;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === `/api/v1/documents/${state.document_id}` || path.startsWith(`/api/v1/eval/tasks/${task.id}/documents/${state.document_id}/`)).toBe(true);
    if (failFormRead && path.includes("/form?")) return Response.json({ status: 503, title: "Synthetic transport interruption" }, { status: 503 });
    if (init?.method === "POST") { labelWrites++; await gate; }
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
    const save = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.saveDraft)!;
    await act(async () => {
      const comment = host.querySelector<HTMLTextAreaElement>('[name="comment-customer"]')!;
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "SYNTHETIC DRAFT NOTE");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => save.click()); await settle();
    expect(labelWrites).toBe(0);
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(field);
    expect(host.textContent).toContain(copy.draftValueRequired);
    expect(host.querySelector(".ann-form")?.textContent).not.toContain(copy.draftSaved);
    const beforeValue: AnnotationForm = await request(`/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`);
    expect(beforeValue.labels).toEqual([]);
    await act(async () => {
      field.focus();
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, 'ТОО «Синтетика»');
      field.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => host.querySelector<HTMLButtonElement>("#synthetic-pick")!.click());
    await act(async () => { save.click(); save.click(); }); await settle();
    expect(labelWrites).toBe(1);
    expect(field.matches(":disabled")).toBe(true);
    expect(host.querySelector('[name="evidence-text"]')!.matches(":disabled")).toBe(true);
    await act(async () => { release(); });
    for (let i = 0; i < 100 && (!written || field.matches(":disabled")); i++) await settle();
    expect(written?.saved[0].evidence).toEqual({ page_no: 1, bbox: [10, 20, 80, 50], text: null });
    expect(written?.saved[0].comment).toBe("SYNTHETIC DRAFT NOTE");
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
    expect(labelWrites).toBe(1);
    expect(form.system).toBeNull();
    expect(form.submitted).toBe(false);
    expect(form.labels[0].evidence).toEqual(written!.saved[0].evidence);
    // An omitted blank label must never be presented as a saved deletion.
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, "");
      field.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => save.click()); await settle();
    expect(labelWrites).toBe(1);
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(field);
    expect(host.textContent).toContain(copy.savedValueCleared);
    expect(host.textContent).not.toContain(copy.draftSaved);
    const unchanged: AnnotationForm = await request(`/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`);
    expect(unchanged.labels[0].id).toBe(form.labels[0].id);
    const absent = field.parentElement!.querySelector<HTMLButtonElement>('button[aria-pressed]')!;
    await act(async () => absent.click());
    written = undefined;
    await act(async () => save.click());
    for (let i = 0; i < 100 && (!written || save.disabled); i++) await settle();
    expect(labelWrites).toBe(2);
    const replaced: AnnotationForm = await request(`/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`);
    expect(replaced.labels[0]).toMatchObject({ flag: "not_present", raw_value: null, supersedes_id: form.labels[0].id });
    expect(host.querySelector(".ann-form")?.textContent).toContain(copy.draftSaved);
    const clear = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.evidenceClear)!;
    await act(async () => clear.click());
    expect(host.querySelector(".ann-form")?.textContent).not.toContain(copy.draftSaved);
    expect(labelWrites).toBe(2);
    const beforeSave: AnnotationForm = await request(`/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`);
    expect(beforeSave.labels[0].id).toBe(replaced.labels[0].id);
    expect(beforeSave.labels[0].evidence).not.toBeNull();
    written = undefined;
    await act(async () => save.click());
    for (let i = 0; i < 100 && (!written || save.disabled); i++) await settle();
    expect(labelWrites).toBe(3);
    const withoutEvidence: AnnotationForm = await request(`/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`);
    expect(withoutEvidence.labels[0]).toMatchObject({ evidence: null, supersedes_id: replaced.labels[0].id });
    expect(host.querySelector(".ann-form")?.textContent).toContain(copy.draftSaved);
  } finally {
    release();
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("recovers keyboard focus from a real invalid-date 422 without saving labels (%s)", async (locale) => {
  const project = await request(`/projects/${state.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic server error focus ${locale}`, project_id: state.project_id, document_ids: [state.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
  const annotator = "Synthetic-Server-Error";
  const formPath = `/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`;
  await request(`/eval/tasks/${task.id}/assignments`, { document_id: state.document_id, annotator, role: "A" });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let rejection: { errors: { field_name: string; code: string }[] } | undefined;
  let posts = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === `/api/v1/documents/${state.document_id}` || path.startsWith(`/api/v1/eval/tasks/${task.id}/documents/${state.document_id}/`)).toBe(true);
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    if (init?.method === "POST") {
      posts++;
      expect(response.status).toBe(422);
      rejection = await response.clone().json();
    }
    return response;
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const copy = annotationCopy(locale);
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: state.document_id, annotator, role: "A" })))));
    for (let i = 0; i < 100 && !host.querySelector('[data-unit="contract_date|"]'); i++) await settle();
    const date = host.querySelector<HTMLInputElement>('[data-unit="contract_date|"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(date, "SYNTHETIC-INVALID-DATE");
      date.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const save = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === copy.saveDraft)!;
    await act(async () => { save.focus(); save.click(); });
    for (let i = 0; i < 100 && (!rejection || date.matches(":disabled")); i++) await settle();
    expect(posts).toBe(1);
    expect(rejection?.errors).toEqual(expect.arrayContaining([expect.objectContaining({ field_name: "contract_date", code: "invalid-date" })]));
    expect(date.value).toBe("SYNTHETIC-INVALID-DATE");
    expect(date.getAttribute("aria-invalid")).toBe("true");
    expect(date.matches(":disabled")).toBe(false);
    expect(document.activeElement).toBe(date);
    const message = document.getElementById(date.getAttribute("aria-describedby")!);
    expect(message?.textContent).toContain(copy.errInvalid_date);
    // Metadata cannot repair the rejected date: keep its error and focus link
    // while allowing the annotator to attach context before correcting it.
    await act(async () => {
      date.focus();
      const comment = host.querySelector<HTMLTextAreaElement>('[name="comment-contract_date"]')!;
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "SYNTHETIC ERROR CONTEXT");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => host.querySelector<HTMLButtonElement>("#synthetic-pick")!.click());
    expect(date.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(date.getAttribute("aria-describedby")!)).toBe(message);
    expect(message?.textContent).toContain(copy.errInvalid_date);
    expect(host.textContent).toContain(copy.errFixFields);
    expect(posts).toBe(1);
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(date, "2024-02-29");
      date.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(date.getAttribute("aria-invalid")).toBe("false");
    expect(date.getAttribute("aria-describedby")).toBeNull();
    expect(host.querySelector('[data-problem="invalid-label"]')).toBeNull();
    expect(host.textContent).not.toContain(copy.errFixFields);
    expect(host.textContent).not.toContain(copy.errInvalid_date);
    expect(posts).toBe(1);
    expect(host.textContent).not.toContain(copy.draftSaved);
    const unchanged: AnnotationForm = await request(formPath);
    expect(unchanged.labels).toEqual([]);
    expect(unchanged.submitted).toBe(false);
    expect(unchanged.system).toBeNull();
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
