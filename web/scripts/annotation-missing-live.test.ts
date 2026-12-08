// @vitest-environment jsdom
/** Synthetic BFF/API setup + source DOM. No label writes or native PDF paint. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeAll, expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { AnnotationForm, AnnotationSchema } from "../src/lib/api/annotation-types";

vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: () => createElement("div", null, "Synthetic PDF paint") }));
const state: { project_id: string; document_id: string; boq_document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
const annotator = "Synthetic missing-decision test";
const tasks = new Map<AnnotationSchema, { id: string; documentId: string }>();
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : {
    method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  expect(response.status).toBe(body === undefined ? 200 : 201);
  return response.json();
}
beforeAll(async () => {
  expect((await request(`/projects/${state.project_id}`)).name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  for (const schema of ["contract_v1", "boq_v1"] as const) {
    const documentId = schema === "contract_v1" ? state.document_id : state.boq_document_id;
    const task = await request("/eval/tasks", {
      name: `Synthetic missing-decision acceptance ${schema}`, project_id: state.project_id,
      document_ids: [documentId], schema, mode: "blind", guideline_version: "ag-1",
    });
    await request(`/eval/tasks/${task.id}/assignments`, { document_id: documentId, annotator, role: "A" });
    tasks.set(schema, { id: task.id, documentId });
    const original = await nativeFetch(`${base}/api/v1/documents/${documentId}/file`);
    expect(original.status).toBe(200);
    expect(original.headers.get("content-type")).toContain("application/pdf");
    expect((await original.arrayBuffer()).byteLength).toBeGreaterThan(0);
  }
});

it.each((["ru", "kk"] as const).flatMap((locale) => (["contract_v1", "boq_v1"] as const).map((schema) => ({ locale, schema }))))("retains unresolved missing decisions through real synthetic form reads ($schema, $locale)", async ({ locale, schema }) => {
  const { id, documentId } = tasks.get(schema)!;
  const formPath = `/eval/tasks/${id}/documents/${documentId}/form?annotator=${encodeURIComponent(annotator)}&role=A`;
  const formBefore: AnnotationForm = await request(formPath);
  expect(formBefore.labels).toEqual([]); expect(formBefore.submitted).toBe(false); expect(formBefore.system).toBeNull();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let reads = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    expect(init?.method ?? "GET").toBe("GET");
    expect([`/api/v1${formPath}`, `/api/v1/documents/${documentId}`]).toContain(String(input));
    reads++;
    const response = await nativeFetch(`${base}${String(input)}`, init);
    expect(response.status).toBe(200); return response;
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host), client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const copy = annotationCopy(locale);
  const button = (text: string) => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === text)!;
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: id, documentId, annotator, role: "A" })))));
    for (let n = 0; n < 100 && !host.querySelector(".ann-form"); n++) await settle();
    expect(host.querySelector(".ann-form")).not.toBeNull();
    if (schema === "boq_v1") await act(async () => button(copy.addLine).click());
    await act(async () => button(copy.submit).click());
    const inputs = [...host.querySelectorAll<HTMLInputElement>('[data-unit][aria-invalid="true"]')];
    expect(inputs.length).toBeGreaterThan(1);
    const count = host.querySelectorAll('[data-testid="missing-fields"] li').length;
    expect(document.activeElement).toBe(inputs[0]);
    expect(document.getElementById(inputs[0].getAttribute("aria-describedby")!)?.textContent).toBe(copy.missingHelp);
    const change = (value: string) => act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(inputs[0], value);
      inputs[0].dispatchEvent(new Event("input", { bubbles: true }));
    });
    await change("   ");
    expect(host.querySelectorAll('[data-testid="missing-fields"] li')).toHaveLength(count);
    await change("SYNTHETIC LOCAL DECISION");
    expect(host.querySelectorAll('[data-testid="missing-fields"] li')).toHaveLength(count - 1);
    expect(inputs[0].getAttribute("aria-invalid")).toBe("false");
    expect(inputs[1].getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(inputs[1].getAttribute("aria-describedby")!)?.textContent).toBe(copy.missingHelp);
    expect(reads).toBe(2);
    const after: AnnotationForm = await request(formPath);
    expect(after.labels).toEqual([]); expect(after.submitted).toBe(false);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
