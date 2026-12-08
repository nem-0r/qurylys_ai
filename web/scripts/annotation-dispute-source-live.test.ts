// @vitest-environment jsdom
/** Existing synthetic labels + actual original download; PDF rendering is simulated. GET-only. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { annotationCopy } from "../src/lib/annotation-copy";
import { DisputeCard } from "../src/components/annotation-disputes";
import { LocalePreview } from "../src/components/i18n-provider";
import type { AnnotationForm, Dispute, TaskDetail } from "../src/lib/api/annotation-types";
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: ({ sourcePage, sourceBbox, onPick }: { sourcePage?: number; sourceBbox?: readonly number[]; onPick?: unknown }) => createElement("div", { "data-pdf-page": sourcePage, "data-pdf-bbox": JSON.stringify(sourceBbox), "data-pdf-picking": String(!!onPick) }, createElement("form", { "data-pdf-navigation": true, onSubmit: (event: { preventDefault: () => void }) => event.preventDefault() }, createElement("button", { type: "submit" }, "Synthetic page navigation"))) }));
const state: { project_id: string; document_id: string; tasks: { task_id: string }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function get<T>(path: string): Promise<T> {
  const response = await nativeFetch(`${base}/api/v1${path}`);
  expect(response.status).toBe(200);
  return response.json();
}
it.each(["ru", "kk"] as const)("opens both stored sources using one authenticated original (%s)", async (locale) => {
  const task = await get<TaskDetail>(`/eval/tasks/${state.tasks[0].task_id}`);
  expect(task.project_id).toBe(state.project_id);
  expect(task.name.startsWith("Synthetic ")).toBe(true);
  const doc = task.documents.find((d) => d.document_id === state.document_id)!;
  const labels = [];
  for (const role of ["A", "B"] as const) {
    const assignment = doc.assignments.find((a) => a.role === role)!;
    expect(assignment.annotator.startsWith("Synthetic")).toBe(true);
    const form = await get<AnnotationForm>(`/eval/tasks/${task.id}/documents/${doc.document_id}/form?annotator=${encodeURIComponent(assignment.annotator)}&role=${role}`);
    expect(form.system).toBeNull();
    labels.push(form.labels.find((l) => l.field_name === "contract_number" && l.evidence)!);
  }
  expect(labels.every((l) => !!l?.evidence)).toBe(true);
  const dispute: Dispute = { unit: { document_id: doc.document_id, field_name: "contract_number", line_key: "" }, a: labels[0], b: labels[1] };
  const reads: string[] = [];
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect([`/api/v1/documents/${doc.document_id}`, `/api/v1/documents/${doc.document_id}/file`]).toContain(path);
    expect(init?.method ?? "GET").toBe("GET");
    reads.push(path);
    const response = await nativeFetch(`${base}${path}`, init);
    expect(response.status).toBe(200);
    return response;
  });
  const createUrl = vi.fn(() => "blob:synthetic-dispute");
  const revokeUrl = vi.fn();
  vi.stubGlobal("URL", class extends URL { static createObjectURL = createUrl; static revokeObjectURL = revokeUrl; });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(DisputeCard, { taskId: task.id, dispute, filename: doc.filename, adjudicator: "Synthetic preview only" })))));
    expect(reads).toEqual([]);
    const buttons = [...host.querySelectorAll<HTMLButtonElement>(".ann-side button")];
    for (const [i, button] of buttons.entries()) {
      await act(async () => { button.focus(); button.click(); });
      expect(document.activeElement).toBe(button);
      for (let n = 0; n < 100 && !host.querySelector("[data-pdf-page]"); n++) await settle();
      await settle();
      expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe(String(labels[i].evidence!.page_no));
      expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-bbox")).toBe(JSON.stringify(labels[i].evidence!.bbox));
      expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-picking")).toBe("false");
    }
    const copy = annotationCopy(locale);
    const takeA = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === copy.takeA)!;
    await act(async () => takeA.click());
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(rationale, "Synthetic navigation check");
      rationale.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(host.querySelector("form form")).toBeNull();
    await act(async () => host.querySelector("[data-pdf-navigation]")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(rationale.value).toBe("Synthetic navigation check");
    expect(host.querySelector('[name="raw"]')?.getAttribute("value")).toBe(labels[0].raw_value);
    expect(host.querySelector('[role="alert"]')).toBeNull();
    expect(reads).toHaveLength(2);
    expect(createUrl).toHaveBeenCalledTimes(1);
    // Simulate a newer append-only label arriving from a later list read. The
    // live API remains GET-only; no synthetic correction is persisted.
    const corrected: Dispute = { ...dispute, a: { ...dispute.a!, id: "synthetic-new-label-version", raw_value: "Synthetic corrected value", evidence: { page_no: 1 }, supersedes_id: dispute.a!.id } };
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(DisputeCard, { taskId: task.id, dispute: corrected, filename: doc.filename, adjudicator: "Synthetic preview only" })))));
    const submit = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === copy.adjudicate)!;
    expect(submit.disabled).toBe(true);
    expect(host.querySelector("[data-dispute-changed]")?.textContent).toContain(copy.disputeChanged);
    expect(rationale.value).toBe("Synthetic navigation check");
    expect(host.querySelector<HTMLInputElement>('[name="raw"]')?.value).toBe(labels[0].raw_value);
    await act(async () => host.querySelector(".ann-dispute form:not([data-pdf-navigation])")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(reads).toHaveLength(2);
    await act(async () => host.querySelector<HTMLButtonElement>("[data-review-dispute]")!.click());
    expect(host.querySelector("[data-dispute-changed]")).toBeNull();
    expect(host.querySelector<HTMLInputElement>('[name="raw"]')?.value).toBe("");
    expect(rationale.value).toBe("Synthetic navigation check");
    expect(document.activeElement).toBe(host.querySelector('select[name="flag"]'));
    expect(reads).toHaveLength(2);
    // Validate the new keyboard recovery against the stored synthetic source,
    // still without publishing any decision.
    await act(async () => submit.click());
    const raw = host.querySelector<HTMLInputElement>('[name="raw"]')!;
    expect(document.activeElement).toBe(raw);
    expect(raw.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(raw.getAttribute("aria-describedby")!)?.textContent).toBe(copy.valueRequired);
    const fill = (input: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement, value: string) => act(async () => {
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value")!.set!.call(input, value);
      input.dispatchEvent(new Event(input instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
    });
    await fill(raw, "Synthetic keyboard correction");
    expect(host.textContent).not.toContain(copy.valueRequired);
    expect(raw.hasAttribute("aria-describedby")).toBe(false);
    await fill(raw, "");
    await act(async () => takeA.click());
    expect(host.textContent).not.toContain(copy.valueRequired);
    expect(raw.value).toBe(corrected.a!.raw_value);
    await fill(raw, "");
    await fill(host.querySelector<HTMLSelectElement>('select[name="flag"]')!, "not_present");
    expect(host.textContent).not.toContain(copy.valueRequired);
    await fill(rationale, "");
    await act(async () => submit.click());
    expect(document.activeElement).toBe(rationale);
    expect(host.textContent).toContain(copy.rationaleRequired);
    await fill(rationale, "Synthetic corrected reasoning");
    expect(host.textContent).not.toContain(copy.rationaleRequired);
    expect(rationale.hasAttribute("aria-describedby")).toBe(false);
    expect(reads).toHaveLength(2);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove();
    expect(revokeUrl).toHaveBeenCalledWith("blob:synthetic-dispute");
    vi.unstubAllGlobals();
  }
});
