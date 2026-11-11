// @vitest-environment jsdom
/** GET-only real-corpus wiring with simulated PDF.js paint, never pixel acceptance. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnalyzerDocument } from "../src/components/analyzer-page";
import { LocalePreview } from "../src/components/i18n-provider";
import { dictionaries } from "../src/lib/locale-store";
import type { DocumentPage } from "../src/lib/api/types";

vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "/simulated-pdf-paint" }, retry: () => {} }) }));
vi.mock("pdfjs-dist", () => ({ GlobalWorkerOptions: {}, getDocument: () => ({
  promise: Promise.resolve({ numPages: pages.length, getPage: async (number: number) => {
    const page = pages.find((page: DocumentPage) => page.page_no === number)!;
    return { getViewport: ({ scale }: { scale: number }) => ({ width: page.width * scale, height: page.height * scale }),
      render: () => ({ promise: Promise.resolve(), cancel: () => {} }) };
  } }), destroy: () => Promise.resolve(),
}) }));
const state = JSON.parse(readFileSync("../var/real_docs/API_STATE.reprocess4.json", "utf8"));
const id = state.documents.Reba2ef9e86a3fbc3.document_id;
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
async function get(path: string) {
  const response = await fetch(`${base}/api/v1${path}`);
  expect(response.status === 200).toBe(true);
  return response.json();
}
const [documentData, jobs, fields, pages, boq] = await Promise.all([
  get(`/documents/${id}`), get(`/documents/${id}/jobs`), get(`/documents/${id}/fields`),
  get(`/documents/${id}/pages`), get(`/documents/${id}/boq-lines`),
]);
it.each(["ru", "kk"] as const)("retains PDF control focus using real-corpus source wiring in %s", async (locale) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => { callback(0); return 1; });
  vi.stubGlobal("cancelAnimationFrame", () => {});
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as CanvasRenderingContext2D);
  const scroll = vi.fn();
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: scroll });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const job = jobs[0];
  client.setQueryData(["document", id], documentData);
  client.setQueryData(["jobs", id], jobs);
  client.setQueryData(["job", job.id], job);
  client.setQueryData(["pages", id, job.id, job.status], pages);
  client.setQueryData(["fields", id, job.id, job.status], fields.fields);
  client.setQueryData(["boq-lines", id, job.id, job.status], boq);
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client },
      createElement(AnalyzerDocument, { id, fieldId: null, source: { page: pages.length + 1 } })))));
    // Deliberately invalid citation against simulated PDF bounds, alongside real
    // API DTOs. This does not claim that the corpus contains a bad citation.
    expect(host.querySelector('.pdf-viewer [role="alert"]')?.textContent === dictionaries[locale].pdf.sourcePageUnavailable).toBe(true);
    expect(host.querySelector(".pdf-highlight")).toBeNull();
    // A synthetic page-only citation wired through the actual document DTOs:
    // transfer focus to the painted page without claiming a located text span.
    const pageOnlyView = () => createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client },
      createElement(AnalyzerDocument, { id, fieldId: null, source: { page: 1 } })));
    await act(async () => root.render(pageOnlyView()));
    expect(host.querySelector('.pdf-viewer [role="alert"]')).toBeNull();
    expect(document.activeElement === host.querySelector("canvas")).toBe(true);
    expect(host.querySelector(".pdf-highlight")).toBeNull();
    const pageOnlyZoom = host.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.zoomIn}"]`)!;
    pageOnlyZoom.focus(); scroll.mockClear();
    await act(async () => root.render(pageOnlyView()));
    expect(document.activeElement === pageOnlyZoom).toBe(true);
    expect(scroll.mock.calls.length === 0).toBe(true);
    const next = host.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.next}"]`)!;
    await act(async () => next.click());
    expect(host.querySelector("canvas")?.getAttribute("aria-label")).toBe(`${dictionaries[locale].pdf.page} 2`);
    const source = host.querySelector<HTMLButtonElement>(".boq-sources button")!;
    expect(!!source).toBe(true);
    await act(async () => source.click());
    expect(host.querySelector('.pdf-viewer [role="alert"]')).toBeNull();
    expect(document.activeElement === host.querySelector(".pdf-highlight")).toBe(true);
    const pageInput = host.querySelector<HTMLInputElement>('input[name="pdf-page"]')!;
    expect(!!pageInput).toBe(true);
    pageInput.focus();
    pageInput.value = String(pages.length);
    await act(async () => pageInput.form!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(host.querySelector("canvas")?.getAttribute("aria-label")).toBe(`${dictionaries[locale].pdf.page} ${pages.length}`);
    expect(document.activeElement === pageInput).toBe(true);
    expect(host.querySelector(".pdf-highlight")).toBeNull();
    await act(async () => source.click());
    expect(document.activeElement === host.querySelector(".pdf-highlight")).toBe(true);
    const zoom = host.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.zoomIn}"]`)!;
    zoom.focus(); scroll.mockClear();
    const left = parseFloat(host.querySelector<HTMLElement>(".pdf-highlight")!.style.left);
    await act(async () => zoom.click());
    expect(document.activeElement === zoom).toBe(true);
    expect(scroll.mock.calls.length === 0).toBe(true);
    const zoomed = parseFloat(host.querySelector<HTMLElement>(".pdf-highlight")!.style.left);
    expect(Math.abs(zoomed - left * 1.25) < 0.0001).toBe(true);
    await act(async () => source.click());
    expect(document.activeElement === host.querySelector(".pdf-highlight")).toBe(true);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
    delete (HTMLElement.prototype as Partial<HTMLElement>).scrollIntoView;
  }
});
