// @vitest-environment jsdom
/** Actual local BFF rejection with source DOM recovery. PDF gestures are simulated. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({
  PdfViewer: ({ onPick }: { onPick?: (pick: unknown) => void }) => createElement("div", null,
    ...[9999, 1].map((page) => createElement("button", { type: "button", key: page, id: `pick-${page}`,
      onClick: () => onPick?.({ page, bbox: [10, 20, 80, 50], pageWidth: 595, pageHeight: 842 }) }, `Synthetic page ${page}`))),
}));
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
it.each(["ru", "kk"] as const)("keeps the actual evidence-page rejection until page correction (%s)", async (locale) => {
  expect((await request(`/projects/${state.project_id}`)).name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic evidence page recovery ${locale}`, project_id: state.project_id, document_ids: [state.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
  const annotator = "Synthetic-Page-Recovery";
  await request(`/eval/tasks/${task.id}/assignments`, { document_id: state.document_id, annotator, role: "A" });
  const formPath = `/eval/tasks/${task.id}/documents/${state.document_id}/form?annotator=${annotator}&role=A`;
  let posts = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === `/api/v1/documents/${state.document_id}` || path.startsWith(`/api/v1/eval/tasks/${task.id}/documents/${state.document_id}/`)).toBe(true);
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    if (init?.method === "POST") {
      posts++;
      expect(response.status).toBe(422);
      expect((await response.clone().json()).errors).toMatchObject([{ field_name: "contract_number", code: "evidence-page" }]);
    }
    return response;
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const copy = annotationCopy(locale);
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  const click = async (selector: string) => act(async () => host.querySelector<HTMLButtonElement>(selector)!.click());
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: state.document_id, annotator, role: "A" })))));
    for (let i = 0; i < 100 && !host.querySelector('[data-unit="contract_number|"]'); i++) await settle();
    const field = host.querySelector<HTMLInputElement>('[data-unit="contract_number|"]')!;
    await act(async () => {
      field.focus();
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, "SYNTHETIC-PAGE-42");
      field.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await click("#pick-9999");
    const save = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === copy.saveDraft)!;
    await act(async () => save.click());
    for (let i = 0; i < 100 && field.getAttribute("aria-invalid") !== "true"; i++) await settle();
    const errorId = field.getAttribute("aria-describedby")!;
    expect(document.getElementById(errorId)?.textContent).toBe(copy.errEvidencePage);
    await act(async () => {
      const span = host.querySelector<HTMLInputElement>('[name="evidence-text"]')!;
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(span, "SYNTHETIC SPAN");
      span.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(field.getAttribute("aria-invalid")).toBe("true");
    await click("#pick-9999");
    expect(document.getElementById(errorId)?.textContent).toBe(copy.errEvidencePage);
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(posts).toBe(1);
    await click("#pick-1");
    expect(field.getAttribute("aria-invalid")).toBe("false");
    expect(document.getElementById(errorId)).toBeNull();
    expect(field.value).toBe("SYNTHETIC-PAGE-42");
    expect(posts).toBe(1);
    expect((await request(formPath)).labels).toEqual([]);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
