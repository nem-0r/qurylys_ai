// @vitest-environment jsdom
/** Real synthetic partial writes through BFF8001; source DOM, no native PDF proof. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import { annotationApi, saveLabelBatches } from "../src/lib/api/annotation";

vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" } }) }));
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: () => createElement("div", null, "Synthetic PDF placeholder") }));
const state = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;

it("protects edits against the actual partially persisted baseline in RU/KK", async () => {
  const project = await nativeFetch(`${base}/api/v1/projects/${state.project_id}`);
  expect(project.status).toBe(200);
  expect((await project.json()).name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  let posts = 0, appended = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    if (!path.startsWith("/api/v1/")) throw new Error("Unexpected endpoint");
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    if (init?.method === "POST" && path.endsWith("/labels")) {
      posts++;
      if (response.ok) appended += (await response.clone().json()).saved.length;
    }
    return response;
  });
  const annotator = "Synthetic-Partial-Baseline";
  try {
    const existing = (await annotationApi.tasks(state.project_id)).find((task) => task.name === "Synthetic partial baseline acceptance");
    const task = existing ?? await annotationApi.createTask({ name: "Synthetic partial baseline acceptance", project_id: state.project_id, document_ids: [state.boq_document_id], schema: "boq_v1", mode: "blind", guideline_version: "ag-1", boq_sample_pages: 1 });
    console.log(JSON.stringify({ task_id: task.id, reused: !!existing }));
    if (!existing) await annotationApi.assign(task.id, { document_id: state.boq_document_id, annotator, role: "A" });
    const empty = await annotationApi.form(task.id, state.boq_document_id, annotator, "A");
    const page = empty.sampled_pages![0];
    if (!existing) await saveLabelBatches(task.id, state.boq_document_id, {
      annotator, role: "A", submit: false,
      labels: Array.from({ length: 286 }, (_, row) => empty.fields.map(({ name }) => ({ field_name: name, line_key: `p${page}:r${row + 1}`, flag: "value" as const, raw_value: name === "row_kind" ? "item" : name === "description" ? "Synthetic item" : name === "unit" ? "м" : "1" }))).flat(),
    }, () => undefined);
    const loaded = await annotationApi.form(task.id, state.boq_document_id, annotator, "A");
    const initialQuantity = Number(loaded.labels.find((label) => label.field_name === "quantity" && label.line_key === `p${page}:r1`)!.raw_value);
    expect(Number.isSafeInteger(initialQuantity)).toBe(true);
    // Form heads have server-defined ordering; the failed unit must belong to
    // the second request in that order, rather than assuming row-major order.
    const rejected = loaded.labels.slice(2000).find((label) => ["quantity", "unit_price", "line_total"].includes(label.field_name));
    expect(rejected).toBeDefined();
    const rejectedRow = Number(rejected!.line_key.split(":r")[1]);
    const rejectedField = rejected!.field_name;
    for (const [index, locale] of (["ru", "kk"] as const).entries()) {
      const host = document.createElement("div"); document.body.append(host);
      const root = createRoot(host);
      const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
      const copy = annotationCopy(locale);
      const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
      const field = (name: string, row: number) => host.querySelector<HTMLInputElement>(`[data-unit="${name}|p${page}:r${row}"]`)!;
      const fill = async (input: HTMLInputElement, value: string) => act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
        input.dispatchEvent(new Event("input", { bubbles: true }));
      });
      try {
        await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: state.boq_document_id, annotator, role: "A" })))));
        for (let n = 0; n < 100 && !field("quantity", 1); n++) await settle();
        expect(field("quantity", 1).value).toBe(String(initialQuantity + index));
        await fill(field("quantity", 1), String(initialQuantity + index + 1));
        await fill(field(rejectedField, rejectedRow), "SYNTHETIC INVALID AMOUNT");
        const before = posts;
        await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === copy.saveDraft)!.click());
        for (let n = 0; n < 100 && !host.textContent?.includes(copy.partialDraftSaved); n++) await settle();
        expect(host.textContent).toContain(copy.partialDraftSaved);
        expect(posts - before).toBe(2);
        const stored = await annotationApi.form(task.id, state.boq_document_id, annotator, "A");
        expect(stored.submitted).toBe(false);
        expect(stored.labels).toHaveLength(2002);
        expect(stored.labels.find((label) => label.field_name === "quantity" && label.line_key === `p${page}:r1`)?.raw_value).toBe(String(initialQuantity + index + 1));
        expect(stored.labels.find((label) => label.field_name === rejectedField && label.line_key === rejected!.line_key)?.raw_value).toBe("1");
        await fill(field(rejectedField, rejectedRow), "1");
        await fill(field("quantity", 1), String(initialQuantity + index));
        const reverted = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(reverted);
        expect(reverted.defaultPrevented).toBe(true);
        await fill(field("quantity", 1), String(initialQuantity + index + 1));
        const clean = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(clean);
        expect(clean.defaultPrevented).toBe(false);
        expect(posts - before).toBe(2);
        // The real first portion committed despite the later422. A new visit
        // with the same QueryClient must load those heads, not the entry cache.
        expect(client.getQueryState(["annotation-form", task.id, state.boq_document_id, annotator, "A"])?.isInvalidated).toBe(true);
        await act(async () => root.render(null));
        await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: state.boq_document_id, annotator, role: "A" })))));
        for (let n = 0; n < 100 && !field("quantity", 1); n++) await settle();
        expect(field("quantity", 1).value).toBe(String(initialQuantity + index + 1));
        expect(field(rejectedField, rejectedRow).value).toBe("1");
        expect(posts - before).toBe(2);
      } finally { await act(async () => root.unmount()); client.clear(); host.remove(); }
    }
    console.log(JSON.stringify({ task_id: task.id, synthetic_assignments: 1, latest_units: 2002, appended_labels_this_invocation: appended, label_posts_this_invocation: posts, locales: ["ru", "kk"], score_calls: 0 }));
  } finally { vi.unstubAllGlobals(); }
}, 30000);
