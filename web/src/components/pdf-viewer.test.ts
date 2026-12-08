// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PdfViewer, type PdfViewerProps } from "./pdf-viewer";
import { LocalePreview } from "./i18n-provider";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AnalyzerDocument } from "./analyzer-page";
import { line, pages } from "@/lib/boq-test-fixture";
import type { ExtractedField } from "@/lib/api/types";
import { api } from "@/lib/api/client";
import { DisputeCard } from "./annotation-disputes";
import { annotationApi } from "@/lib/api/annotation";
import type { Dispute } from "@/lib/api/annotation-types";
import { AnnotationWorkspace } from "./annotation-workspace";
import { annotationCopy } from "@/lib/annotation-copy";

const pdf = vi.hoisted(() => ({ getDocument: vi.fn(), getPage: vi.fn(), render: vi.fn(), destroy: vi.fn(), cancel: vi.fn() }));
vi.mock("pdfjs-dist", () => ({ GlobalWorkerOptions: {}, getDocument: pdf.getDocument }));
vi.mock("./use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" }, retry: vi.fn() }) }));

let root: Root;
let container: HTMLDivElement;
const evidence = { page: 1, bbox: [10, 20, 100, 40] as const, pageWidth: 600, pageHeight: 800 };
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
const page = () => ({ getViewport: ({ scale }: { scale: number }) => ({ width: 600 * scale, height: 800 * scale }), render: pdf.render });
async function show(props: Partial<PdfViewerProps> = {}, locale: Locale = "ru") {
  await act(async () => { root.render(createElement(LocalePreview, { locale }, createElement(PdfViewer, { fileUrl: "blob:synthetic", evidence, ...props }))); });
}
async function click(label: string) {
  const button = container.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);
  expect(button, label).toBeTruthy();
  await act(async () => button!.click());
}
function pageNumber() { return container.querySelector("canvas")?.getAttribute("aria-label"); }

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => { callback(0); return 1; });
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as CanvasRenderingContext2D);
  HTMLElement.prototype.scrollIntoView = vi.fn();
  pdf.getPage.mockReset().mockImplementation(async () => page());
  pdf.render.mockReset().mockImplementation(() => ({ promise: Promise.resolve(), cancel: pdf.cancel }));
  pdf.getDocument.mockReset().mockImplementation(() => ({ promise: Promise.resolve({ numPages: 3, getPage: pdf.getPage }), destroy: pdf.destroy }));
  pdf.destroy.mockClear(); pdf.cancel.mockClear();
  container = document.createElement("div"); document.body.append(container);
  root = createRoot(container);
});
afterEach(async () => {
  await act(async () => root.unmount());
  container.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe("PDF navigation with live Analyzer rerenders", () => {
  it.each(["ru", "kk"] as const)("explains unavailable source pages and recovers on valid selection in %s", async (locale) => {
    const message = locale === "ru"
      ? "Страница источника недоступна в этом PDF. Выберите страницу вручную."
      : "Дереккөз беті бұл PDF ішінде қолжетімсіз. Бетті қолмен таңдаңыз.";
    await show({ evidence: undefined, sourcePage: 4 }, locale);
    expect(container.querySelector('[role="alert"]')?.textContent).toBe(message);
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 1`);
    expect(pdf.getPage.mock.calls.every(([number]) => number >= 1 && number <= 3)).toBe(true);
    await click(dictionaries[locale].pdf.next);
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 2`);
    expect(container.querySelector('[role="alert"]')?.textContent).toBe(message);
    await show({ evidence: { ...evidence, page: 3 } }, locale);
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 3`);
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it.each([0, -1, 1.5, 4, NaN, Infinity])("reports invalid evidence page %j without reading it", async (number) => {
    await show({ evidence: { ...evidence, page: number } });
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("Страница источника недоступна");
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    expect(pdf.getPage.mock.calls.every(([number]) => number >= 1 && number <= 3)).toBe(true);
  });
  it("waits for actual PDF bounds before declaring a source unavailable", async () => {
    const pending = deferred<{ numPages: number; getPage: typeof pdf.getPage }>();
    pdf.getDocument.mockImplementationOnce(() => ({ promise: pending.promise, destroy: pdf.destroy }));
    await show({ evidence: undefined, sourcePage: 4 });
    expect(container.querySelector('[role="alert"]')).toBeNull();
    await act(async () => pending.resolve({ numPages: 3, getPage: pdf.getPage }));
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("Страница источника недоступна");
    await show({ evidence: undefined, sourcePage: undefined });
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });
  it.each(["ru", "kk"] as const)("jumps directly across a large PDF and retains input focus in %s", async (locale) => {
    pdf.getDocument.mockImplementationOnce(() => ({ promise: Promise.resolve({ numPages: 1270, getPage: pdf.getPage }), destroy: pdf.destroy }));
    await show({}, locale);
    const input = container.querySelector<HTMLInputElement>('input[name="pdf-page"]');
    expect(input).toBeTruthy();
    expect(input!.labels?.[0]?.textContent).toContain(dictionaries[locale].pdf.page);
    input!.focus();
    input!.value = "1270";
    await act(async () => input!.form!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 1270`);
    expect(pdf.getPage).toHaveBeenLastCalledWith(1270);
    expect(document.activeElement).toBe(input);
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    await show({ evidence: { ...evidence } }, locale);
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 1270`);
    expect(input!.value).toBe("1270");
    await click(dictionaries[locale].pdf.previous);
    expect(input!.value).toBe("1269");
    await show({ selectionKey: 1 }, locale);
    expect(input!.value).toBe("1");
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it.each(["", "0", "-1", "4", "1.5"])("refuses invalid direct page %j without issuing a PDF read", async (value) => {
    await show();
    const input = container.querySelector<HTMLInputElement>('input[name="pdf-page"]');
    expect(input).toBeTruthy();
    input!.value = value;
    pdf.getPage.mockClear();
    await act(async () => input!.form!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(pageNumber()).toBe("Страница 1");
    expect(pdf.getPage).not.toHaveBeenCalled();
    expect(input!.checkValidity()).toBe(false);
  });
  it("disables direct page navigation until PDF page count is available", async () => {
    const pending = deferred<{ numPages: number; getPage: typeof pdf.getPage }>();
    pdf.getDocument.mockImplementationOnce(() => ({ promise: pending.promise, destroy: pdf.destroy }));
    await show();
    const input = container.querySelector<HTMLInputElement>('input[name="pdf-page"]');
    expect(input).toBeTruthy();
    expect(input!.disabled).toBe(true);
    expect(input!.form!.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
    await act(async () => pending.resolve({ numPages: 3, getPage: pdf.getPage }));
    expect(input!.disabled).toBe(false);
    expect(input!.max).toBe("3");
  });
  it("keeps manual navigation when a refetch rebuilds equivalent evidence", async () => {
    await show();
    await click(dictionaries.ru.pdf.next);
    expect(pageNumber()).toBe("Страница 2");
    await show({ evidence: { ...evidence, bbox: [...evidence.bbox] } });
    expect(pageNumber()).toBe("Страница 2");
  });
  it.each(["ru", "kk"] as const)("respects reduced motion on source selection and reselection in %s", async (locale) => {
    const matchMedia = vi.fn().mockReturnValue({ matches: true });
    vi.stubGlobal("matchMedia", matchMedia);
    await show({ selectionKey: 1 }, locale);
    expect(matchMedia).toHaveBeenCalledWith("(prefers-reduced-motion: reduce)");
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenLastCalledWith({ block: "center", inline: "center", behavior: "instant" });
    expect(document.activeElement).toBe(container.querySelector(".pdf-highlight"));
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.zoomIn}"]`)!;
    zoom.focus();
    const calls = vi.mocked(HTMLElement.prototype.scrollIntoView).mock.calls.length;
    await click(dictionaries[locale].pdf.zoomIn);
    expect(document.activeElement).toBe(zoom);
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalledTimes(calls);
    // Read the current preference on each deliberate selection, not only on mount.
    matchMedia.mockReturnValue({ matches: false });
    await show({ selectionKey: 2 }, locale);
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenLastCalledWith({ block: "center", inline: "center", behavior: "smooth" });
    expect(document.activeElement).toBe(container.querySelector(".pdf-highlight"));
  });
  it("does not steal focus when equivalent evidence is recreated", async () => {
    await show();
    const next = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.pdf.next}"]`)!;
    next.focus();
    await show({ evidence: { ...evidence } });
    expect(document.activeElement).toBe(next);
  });
  it.each(["ru", "kk"] as const)("keeps keyboard focus on zoom controls in %s", async (locale) => {
    await show({}, locale);
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.zoomIn}"]`)!;
    zoom.focus();
    vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();
    await click(dictionaries[locale].pdf.zoomIn);
    expect(document.activeElement).toBe(zoom);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
    expect(container.querySelector<HTMLElement>(".pdf-highlight")!.style.left).toBe("12.5px");
  });
  it.each(["ru", "kk"] as const)("keeps manual paging focus on return to a highlighted page in %s", async (locale) => {
    await show({}, locale);
    await click(dictionaries[locale].pdf.next);
    const previous = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.previous}"]`)!;
    previous.focus();
    vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();
    await click(dictionaries[locale].pdf.previous);
    expect(document.activeElement).toBe(previous);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it("preserves control focus across viewport resize while updating the overlay", async () => {
    let resize!: ResizeObserverCallback;
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: ResizeObserverCallback) { resize = callback; }
      observe() {} disconnect() {}
    });
    await show();
    const next = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.pdf.next}"]`)!;
    next.focus();
    vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();
    await act(async () => resize([{ contentRect: { width: 348 } } as ResizeObserverEntry], {} as ResizeObserver));
    expect(document.activeElement).toBe(next);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
    expect(container.querySelector<HTMLElement>(".pdf-highlight")!.style.left).toBe("5px");
  });
  it("focuses a source selected again after a page-only citation", async () => {
    await show();
    await show({ evidence: undefined, sourcePage: 2 });
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.pdf.zoomIn}"]`)!;
    zoom.focus();
    await show();
    expect(document.activeElement).toBe(container.querySelector(".pdf-highlight"));
  });
  it("waits for a deferred source paint before transferring focus once", async () => {
    await show();
    const pending = deferred<void>();
    pdf.render.mockImplementationOnce(() => ({ promise: pending.promise, cancel: pdf.cancel }));
    await show({ evidence: { ...evidence, page: 2 } });
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.pdf.zoomIn}"]`)!;
    zoom.focus();
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    await act(async () => pending.resolve());
    expect(document.activeElement).toBe(container.querySelector(".pdf-highlight"));
    zoom.focus();
    await click(dictionaries.ru.pdf.zoomIn);
    expect(document.activeElement).toBe(zoom);
  });
  it("focuses the source again on deliberate reselection after zoom", async () => {
    await show({ selectionKey: 1 });
    await click(dictionaries.ru.pdf.zoomIn);
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.pdf.zoomIn}"]`)!;
    zoom.focus();
    await show({ selectionKey: 2 });
    expect(document.activeElement).toBe(container.querySelector(".pdf-highlight"));
  });
  it("navigates to a newly selected source and uses its geometry", async () => {
    await show();
    await show({ evidence: { ...evidence, page: 3, bbox: [100, 200, 200, 240] } });
    expect(pageNumber()).toBe("Страница 3");
    const highlight = container.querySelector<HTMLElement>(".pdf-highlight")!;
    expect(highlight.style.left).toBe("100px");
    expect(highlight.style.top).toBe("200px");
  });
  it("hides previous-page pixels and highlights while the next page is loading", async () => {
    await show({ evidence: { ...evidence, page: 2 } });
    await click(dictionaries.ru.pdf.previous);
    const pending = deferred<ReturnType<typeof page>>();
    pdf.getPage.mockImplementationOnce(() => pending.promise);
    await click(dictionaries.ru.pdf.next);
    expect(container.querySelector(".pdf-stage")?.getAttribute("aria-busy")).toBe("true");
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    expect(container.querySelector<HTMLElement>(".pdf-page")!.style.visibility).toBe("hidden");
    await act(async () => pending.resolve(page()));
    expect(container.querySelector(".pdf-stage")?.getAttribute("aria-busy")).toBe("false");
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it("ignores late results from a cancelled page request", async () => {
    await show();
    const pending = deferred<ReturnType<typeof page>>();
    pdf.getPage.mockImplementationOnce(() => pending.promise);
    await click(dictionaries.ru.pdf.next);
    await click(dictionaries.ru.pdf.next);
    const renders = pdf.render.mock.calls.length;
    await act(async () => pending.resolve(page()));
    expect(pageNumber()).toBe("Страница 3");
    expect(pdf.render).toHaveBeenCalledTimes(renders);
  });
  it("waits for a fresh paint when returning during an unfinished render", async () => {
    await show();
    const away = deferred<void>();
    pdf.render.mockImplementationOnce(() => ({ promise: away.promise, cancel: pdf.cancel }));
    await click(dictionaries.ru.pdf.next);
    const back = deferred<void>();
    pdf.render.mockImplementationOnce(() => ({ promise: back.promise, cancel: pdf.cancel }));
    await click(dictionaries.ru.pdf.previous);
    expect(container.querySelector(".pdf-stage")?.getAttribute("aria-busy")).toBe("true");
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    await act(async () => away.resolve());
    expect(container.querySelector(".pdf-stage")?.getAttribute("aria-busy")).toBe("true");
    await act(async () => back.resolve());
    expect(container.querySelector(".pdf-stage")?.getAttribute("aria-busy")).toBe("false");
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it("returns to a deliberately reselected source even when its geometry is unchanged", async () => {
    await show({ selectionKey: 1 });
    await click(dictionaries.ru.pdf.next);
    await show({ selectionKey: 2 });
    expect(pageNumber()).toBe("Страница 1");
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it("navigates a page-only source link without inventing a highlight", async () => {
    await show({ evidence: undefined, sourcePage: 2 });
    expect(pageNumber()).toBe("Страница 2");
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    await click(dictionaries.ru.pdf.next);
    await show({ evidence: undefined, sourcePage: 2 });
    expect(pageNumber()).toBe("Страница 3");
  });
  it.each(["ru", "kk"] as const)("focuses page-only sources once, preserving manual controls in %s", async (locale) => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    const props = { evidence: undefined, sourcePage: 2, selectionKey: 1 };
    await show(props, locale);
    const canvas = container.querySelector("canvas")!;
    expect(document.activeElement).toBe(canvas);
    expect(canvas.getAttribute("aria-label")).toBe(`${dictionaries[locale].pdf.page} 2`);
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenLastCalledWith({ block: "center", inline: "center", behavior: "instant" });
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.zoomIn}"]`)!;
    zoom.focus();
    vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();
    await click(dictionaries[locale].pdf.zoomIn);
    await show({ ...props }, locale);
    expect(document.activeElement).toBe(zoom);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
    await click(dictionaries[locale].pdf.next);
    const previous = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.previous}"]`)!;
    previous.focus();
    await click(dictionaries[locale].pdf.previous);
    expect(document.activeElement).toBe(previous);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
    await show({ ...props, selectionKey: 2 }, locale);
    expect(document.activeElement).toBe(canvas);
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("waits for page-only source paint before focusing in %s", async (locale) => {
    await show({ evidence: undefined }, locale);
    const pending = deferred<void>();
    pdf.render.mockImplementationOnce(() => ({ promise: pending.promise, cancel: pdf.cancel }));
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries[locale].pdf.zoomIn}"]`)!;
    zoom.focus();
    vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();
    await show({ evidence: undefined, sourcePage: 2 }, locale);
    expect(document.activeElement).toBe(zoom);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
    await act(async () => pending.resolve());
    expect(document.activeElement).toBe(container.querySelector("canvas"));
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalledTimes(1);
  });
  it.each([undefined, 0, 4])("does not focus an unselected or unavailable page-only source %j", async (sourcePage) => {
    await show();
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.pdf.zoomIn}"]`)!;
    zoom.focus();
    vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();
    await show({ evidence: undefined, sourcePage });
    expect(document.activeElement).toBe(zoom);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
  });
  it("does not focus a page-only source whose paint failed", async () => {
    await show();
    const zoom = container.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.pdf.zoomIn}"]`)!;
    zoom.focus();
    vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();
    pdf.render.mockImplementationOnce(() => ({ promise: Promise.reject(new Error("Synthetic paint failure")), cancel: pdf.cancel }));
    await show({ evidence: undefined, sourcePage: 2 });
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(dictionaries.ru.pdf.error);
    expect(document.activeElement).toBe(zoom);
    expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
  });
  it("hides the old original immediately when the file changes", async () => {
    await show();
    const pending = deferred<{ numPages: number; getPage: typeof pdf.getPage }>();
    pdf.getDocument.mockImplementationOnce(() => ({ promise: pending.promise, destroy: pdf.destroy }));
    await show({ fileUrl: "blob:another-synthetic" });
    expect(container.querySelector(".pdf-stage")?.getAttribute("aria-busy")).toBe("true");
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    expect(container.querySelector<HTMLElement>(".pdf-page")!.style.visibility).toBe("hidden");
    expect(pdf.destroy).toHaveBeenCalledTimes(1);
    await act(async () => pending.resolve({ numPages: 3, getPage: pdf.getPage }));
    expect(container.querySelector(".pdf-stage")?.getAttribute("aria-busy")).toBe("false");
  });
  it("does not reuse a destroyed document or its error when reopening a previous URL", async () => {
    pdf.getDocument.mockImplementationOnce(() => ({ promise: Promise.reject(new Error("first load failed")), destroy: pdf.destroy }));
    await show();
    await show({ fileUrl: "blob:another-synthetic" });
    expect(container.querySelector('[role="alert"]')).toBeNull();
    await show();
    expect(pdf.getDocument).toHaveBeenCalledTimes(3);
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it.each(["ru", "kk"] as const)("retains navigation when switching to %s", async (locale) => {
    await show(); await click(dictionaries.ru.pdf.next);
    await show({ evidence: { ...evidence } }, locale);
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 2`);
    expect(container.textContent).toContain(dictionaries[locale].pdf.of);
  });
  it("retries a failed load and destroys its previous task", async () => {
    pdf.getDocument.mockImplementationOnce(() => ({ promise: Promise.reject(new Error("synthetic failure")), destroy: pdf.destroy }));
    await show();
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(dictionaries.ru.pdf.error);
    const retry = container.querySelector<HTMLButtonElement>(".pdf-error button")!;
    await act(async () => retry.click());
    expect(pdf.destroy).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
  it("retries a failed page render without retaining its old error or overlay", async () => {
    pdf.render.mockImplementationOnce(() => ({ promise: Promise.reject(new Error("synthetic render failure")), cancel: pdf.cancel }));
    await show();
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(dictionaries.ru.pdf.error);
    expect(container.querySelector(".pdf-highlight")).toBeNull();
    await act(async () => container.querySelector<HTMLButtonElement>(".pdf-error button")!.click());
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(container.querySelector(".pdf-highlight")).toBeTruthy();
  });
});

describe("Analyzer source selection wiring", () => {
  it.each(["ru", "kk"] as const)("recovers page metadata on explicit retry in %s without reprocessing", async (locale) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity, refetchOnMount: false } } });
    client.setQueryData(["document", "doc"], { id: "doc", doc_type: "boq", filename_original: "synthetic.pdf" });
    client.setQueryData(["jobs", "doc"], []);
    client.setQueryData(["fields", "doc", undefined, undefined], []);
    const key = ["pages", "doc", undefined, undefined];
    client.setQueryData(key, []);
    client.getQueryCache().find({ queryKey: key })!.setState({ status: "error", error: new Error("Synthetic metadata outage") });
    client.setQueryData(["boq-lines", "doc", undefined, undefined], { extraction_run_id: "run", lines: [line] });
    const retry = vi.spyOn(api, "pages").mockResolvedValue(pages);
    const reprocess = vi.spyOn(api, "reprocess");
    try {
      await act(async () => root.render(createElement(QueryClientProvider, { client }, createElement(LocalePreview, { locale }, createElement(AnalyzerDocument, { id: "doc", fieldId: null, source: { page: 2, bbox: [10, 10, 20, 20] } })))));
      expect(container.textContent).toContain(dictionaries[locale].analyzer.pagesError);
      expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 2`);
      expect(container.querySelector(".pdf-highlight")).toBeNull();
      expect(retry).not.toHaveBeenCalled();
      const button = Array.from(container.querySelectorAll("button")).find((item) => item.textContent === dictionaries[locale].common.retry);
      expect(button).toBeTruthy();
      await act(async () => { button!.click(); await new Promise((resolve) => setTimeout(resolve, 20)); });
      expect(retry).toHaveBeenCalledExactlyOnceWith("doc");
      expect(container.textContent).not.toContain(dictionaries[locale].analyzer.pagesError);
      expect(container.querySelector(".pdf-highlight")).toBeTruthy();
      expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 2`);
      expect(reprocess).not.toHaveBeenCalled();
    } finally {
      await act(async () => root.unmount());
      client.clear();
      root = createRoot(container);
    }
  });
  it.each(["contract", "boq"])("can deliberately reselect the same %s source after manual paging", async (kind) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    const field: ExtractedField = {
      id: "amount", field_name: "total_amount", value_type: "decimal", current_value: "200.02", normalized_value: "200.02", raw_value: "200.02",
      candidate_value: null, review_seq: 0, method: "rule", rule_id: "synthetic", uncalibrated_confidence: null,
      evidence_status: "located", evidence: [{ page_no: 1, bbox: [...evidence.bbox], page_width: 600, page_height: 800, text_span: "Synthetic", source: "text" }],
      validation_status: "unchecked", reviews: [],
    };
    client.setQueryData(["document", "doc"], { id: "doc", doc_type: kind, filename_original: "synthetic.pdf" });
    client.setQueryData(["jobs", "doc"], []);
    client.setQueryData(["fields", "doc", undefined, undefined], kind === "contract" ? [field] : []);
    client.setQueryData(["pages", "doc", undefined, undefined], pages);
    client.setQueryData(["boq-lines", "doc", undefined, undefined], { extraction_run_id: "run", lines: kind === "boq" ? [line] : [] });
    try {
      await act(async () => root.render(createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id: "doc", fieldId: null, source: {} }))));
      const label = kind === "contract" ? dictionaries.ru.analyzer.source : dictionaries.ru.boq.rowSource;
      const source = Array.from(container.querySelectorAll("button")).find((button) => kind === "contract" ? button.textContent === label : button.textContent?.startsWith(`${label} ·`))!;
      expect(source).toBeTruthy();
      await act(async () => source.click());
      expect(container.querySelector(".pdf-highlight")).toBeTruthy();
      await click(dictionaries.ru.pdf.next);
      expect(pageNumber()).toBe("Страница 2");
      await act(async () => source.click());
      expect(pageNumber()).toBe("Страница 1");
      expect(container.querySelector(".pdf-highlight")).toBeTruthy();
    } finally {
      await act(async () => root.unmount());
      client.clear();
      root = createRoot(container);
    }
  });
});

describe("annotation evidence picking", () => {
  async function layer() {
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
    const el = container.querySelector<HTMLElement>('[data-testid="pdf-pick-layer"]')!;
    expect(el).toBeTruthy();
    el.getBoundingClientRect = () => ({ left: 0, top: 0, width: 600, height: 800, right: 600, bottom: 800, x: 0, y: 0, toJSON: () => ({}) });
    return el;
  }
  const fire = (el: Element, type: string, x: number, y: number) =>
    act(async () => { el.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: x, clientY: y, button: 0 })); });
  it("has no pick layer unless a handler is provided", async () => {
    await show({ evidence: undefined });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
    expect(container.querySelector('[data-testid="pdf-pick-layer"]')).toBeNull();
  });
  it("reports a click as page-only and a drag as a PDF-point rectangle", async () => {
    const onPick = vi.fn();
    await show({ evidence: undefined, onPick });
    const el = await layer();
    await fire(el, "pointerdown", 100, 100); await fire(el, "pointerup", 101, 100);
    expect(onPick).toHaveBeenLastCalledWith({ page: 1, pageWidth: 600, pageHeight: 800 });
    await fire(el, "pointerdown", 150, 200); await fire(el, "pointermove", 50, 80); await fire(el, "pointerup", 50, 80);
    expect(onPick).toHaveBeenLastCalledWith({ page: 1, bbox: [50, 80, 150, 200], pageWidth: 600, pageHeight: 800 });
  });
  it.each([
    [100, 100, 100, 200],
    [100, 100, 200, 100],
    [100.01, 100, 100.04, 200],
    [-50, 100, -10, 200],
  ])("keeps zero-area drag (%s, %s) to (%s, %s) as page-only evidence", async (x0, y0, x1, y1) => {
    const onPick = vi.fn();
    await show({ evidence: undefined, onPick });
    const el = await layer();
    await fire(el, "pointerdown", x0, y0);
    await fire(el, "pointerup", x1, y1);
    expect(onPick).toHaveBeenCalledExactlyOnceWith({ page: 1, pageWidth: 600, pageHeight: 800 });
    expect(el.querySelector(".pdf-highlight")).toBeNull();
  });
  it.each(["next", "zoomIn"] as const)("discards a drag after %s changes the painted page", async (control) => {
    const onPick = vi.fn();
    await show({ evidence: undefined, onPick });
    await fire(await layer(), "pointerdown", 50, 80);
    await click(dictionaries.ru.pdf[control]);
    const fresh = await layer();
    expect(fresh.querySelector(".pdf-highlight")).toBeNull();
    await fire(fresh, "pointerup", 150, 200);
    expect(onPick).not.toHaveBeenCalled();
    // A new gesture on the new paint still works.
    await fire(fresh, "pointerdown", 50, 80);
    await fire(fresh, "pointerup", 150, 200);
    expect(onPick).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("discards evidence gestures when the active annotation unit changes in %s", async (locale) => {
    const onPick = vi.fn();
    await show({ evidence: undefined, onPick, pickKey: "customer|" }, locale);
    await fire(await layer(), "pointerdown", 50, 80);
    await show({ evidence: undefined, onPick, pickKey: "contractor|" }, locale);
    const fresh = await layer();
    await fire(fresh, "pointerup", 150, 200);
    expect(onPick).not.toHaveBeenCalled();
    await fire(fresh, "pointerdown", 50, 80);
    await show({ evidence: undefined, onPick, pickKey: "contractor|" }, locale);
    await fire(await layer(), "pointerup", 150, 200);
    expect(onPick).toHaveBeenCalledExactlyOnceWith({ page: 1, bbox: [50, 80, 150, 200], pageWidth: 600, pageHeight: 800 });
  });
  it.each(["gesture", "preview"] as const)("clears %s when picking is disabled and re-enabled", async (state) => {
    const onPick = vi.fn();
    const props = { evidence: undefined, onPick, pickKey: "customer|" };
    await show(props);
    const el = await layer();
    await fire(el, "pointerdown", 50, 80);
    if (state === "preview") await fire(el, "pointerup", 150, 200);
    onPick.mockClear();
    await show({ ...props, onPick: undefined });
    expect(container.querySelector('[data-testid="pdf-pick-layer"]')).toBeNull();
    await show(props);
    const fresh = await layer();
    expect(fresh.querySelector(".pdf-highlight")).toBeNull();
    await fire(fresh, "pointerup", 150, 200);
    expect(onPick).not.toHaveBeenCalled();
    await fire(fresh, "pointerdown", 50, 80);
    await fire(fresh, "pointerup", 150, 200);
    expect(onPick).toHaveBeenCalledTimes(1);
  });
  it("hides a picked rectangle belonging to another annotation unit", async () => {
    const onPick = vi.fn();
    await show({ evidence: undefined, onPick, pickKey: "quantity|p1:r1" });
    const el = await layer();
    await fire(el, "pointerdown", 50, 80);
    await fire(el, "pointerup", 150, 200);
    expect(el.querySelector(".pdf-highlight")).not.toBeNull();
    await show({ evidence: undefined, onPick, pickKey: "quantity|p1:r2" });
    expect((await layer()).querySelector(".pdf-highlight")).toBeNull();
  });
  it("cancels a drag when pointer capture is lost", async () => {
    const onPick = vi.fn();
    await show({ evidence: undefined, onPick });
    const el = await layer();
    await fire(el, "pointerdown", 50, 80);
    await fire(el, "lostpointercapture", 100, 150);
    await fire(el, "pointerup", 150, 200);
    expect(onPick).not.toHaveBeenCalled();
  });
  it("keeps a second pointer from replacing or completing the active drag", async () => {
    const onPick = vi.fn();
    await show({ evidence: undefined, onPick });
    const el = await layer();
    const point = async (type: string, pointerId: number, x: number, y: number) => {
      const event = new MouseEvent(type, { bubbles: true, clientX: x, clientY: y, button: 0 });
      Object.defineProperty(event, "pointerId", { value: pointerId });
      await act(async () => { el.dispatchEvent(event); });
    };
    await point("pointerdown", 1, 50, 80);
    await point("pointerdown", 2, 200, 300);
    await point("pointermove", 2, 300, 400);
    await point("pointerup", 2, 300, 400);
    expect(onPick).not.toHaveBeenCalled();
    await point("pointerup", 1, 150, 200);
    expect(onPick).toHaveBeenCalledExactlyOnceWith({ page: 1, bbox: [50, 80, 150, 200], pageWidth: 600, pageHeight: 800 });
  });
  it("reports the current page after navigation", async () => {
    const onPageChange = vi.fn();
    await show({ evidence: undefined, onPick: vi.fn(), onPageChange });
    expect(onPageChange).toHaveBeenLastCalledWith(1);
    await click(dictionaries.ru.pdf.next);
    expect(onPageChange).toHaveBeenLastCalledWith(2);
  });
});

// Annotation wire evidence stores points but no page dimensions.
it.each(["ru", "kk"] as const)("highlights annotation source bounds using loaded PDF dimensions (%s)", async (locale) => {
  await show({ evidence: undefined, sourcePage: 1, sourceBbox: [10, 20, 100, 40], selectionKey: 1 }, locale);
  const highlight = container.querySelector<HTMLElement>(".pdf-highlight");
  expect(highlight).not.toBeNull();
  expect(highlight!.style.left).toBe("10px");
  expect(highlight!.style.top).toBe("20px");
  await show({ evidence: undefined, sourcePage: 1, selectionKey: 2 }, locale);
  expect(container.querySelector(".pdf-highlight")).toBeNull();
});

it("scales annotation bounds with the actual original size and zoom", async () => {
  pdf.getPage.mockImplementation(async () => ({ getViewport: ({ scale }: { scale: number }) => ({ width: 300 * scale, height: 400 * scale }), render: pdf.render }));
  const props = { evidence: undefined, sourcePage: 2, sourceBbox: [10, 20, 100, 40] as const, selectionKey: 1 };
  await show(props);
  expect(pageNumber()).toBe("Страница 2");
  expect(container.querySelector<HTMLElement>(".pdf-highlight")!.style.left).toBe("20px");
  await click(dictionaries.ru.pdf.zoomIn);
  expect(container.querySelector<HTMLElement>(".pdf-highlight")!.style.left).toBe("25px");
});
it("rejects annotation bounds outside the original instead of drawing them", async () => {
  await show({ evidence: undefined, sourcePage: 1, sourceBbox: [10, 20, 601, 40] });
  expect(container.querySelector(".pdf-highlight")).toBeNull();
  expect(container.textContent).toContain(dictionaries.ru.pdf.invalidEvidence);
});


describe("annotation visible-page readiness", () => {
  it("reports no attachable page until loading and painting finish", async () => {
    const load = deferred<{ numPages: number; getPage: typeof pdf.getPage }>();
    const paint = deferred<void>();
    pdf.getDocument.mockImplementationOnce(() => ({ promise: load.promise, destroy: pdf.destroy }));
    pdf.render.mockImplementation(() => ({ promise: paint.promise, cancel: pdf.cancel }));
    const onPageChange = vi.fn();
    await show({ evidence: undefined, onPageChange });
    expect(onPageChange).toHaveBeenLastCalledWith(null);
    await act(async () => load.resolve({ numPages: 3, getPage: pdf.getPage }));
    expect(onPageChange).toHaveBeenLastCalledWith(null);
    await act(async () => paint.resolve());
    expect(onPageChange).toHaveBeenLastCalledWith(1);
  });
  it("revokes the previous page during navigation, failure and original replacement", async () => {
    const onPageChange = vi.fn();
    await show({ evidence: undefined, onPageChange });
    expect(onPageChange).toHaveBeenLastCalledWith(1);
    const paint = deferred<void>();
    pdf.render.mockImplementationOnce(() => ({ promise: paint.promise, cancel: pdf.cancel }));
    await click(dictionaries.ru.pdf.next);
    expect(onPageChange).toHaveBeenLastCalledWith(null);
    await act(async () => paint.reject(new Error("Synthetic failed paint")));
    expect(onPageChange).toHaveBeenLastCalledWith(null);
    const load = deferred<{ numPages: number; getPage: typeof pdf.getPage }>();
    pdf.getDocument.mockImplementationOnce(() => ({ promise: load.promise, destroy: pdf.destroy }));
    await show({ evidence: undefined, fileUrl: "blob:replacement", onPageChange });
    expect(onPageChange).toHaveBeenLastCalledWith(null);
    await act(async () => load.resolve({ numPages: 3, getPage: pdf.getPage }));
    expect(onPageChange).toHaveBeenLastCalledWith(1);
    await act(async () => root.render(null));
    expect(onPageChange).toHaveBeenLastCalledWith(null);
  });
});

it.each(["ru", "kk"] as const)("workspace only attaches a page painted by the actual viewer (%s)", async (locale) => {
  const load = deferred<{ numPages: number; getPage: typeof pdf.getPage }>();
  pdf.getDocument.mockImplementationOnce(() => ({ promise: load.promise, destroy: pdf.destroy }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-form", "t-ready", "d-ready", "Synthetic", "A"], {
    task_id: "t-ready", document_id: "d-ready", schema: "contract_v1", mode: "blind", guideline_version: "ag-1",
    fields: [{ name: "customer", value_type: "party", scored: true }], labels: [], submitted: false, system: null,
  });
  client.setQueryData(["document", "d-ready"], { id: "d-ready", filename_original: "synthetic.pdf" });
  const copy = annotationCopy(locale);
  const attach = () => [...container.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.startsWith(copy.evidenceAttachPage))!;
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, {
      taskId: "t-ready", documentId: "d-ready", annotator: "Synthetic", role: "A",
    })))));
    await act(async () => container.querySelector<HTMLInputElement>('[data-unit="customer|"]')!.focus());
    expect(attach().disabled).toBe(true);
    await act(async () => load.resolve({ numPages: 3, getPage: pdf.getPage }));
    expect(attach().disabled).toBe(false);
    await act(async () => attach().click());
    expect(container.querySelector(".ann-evidence .ann-chip")?.textContent).toContain(`${copy.evidencePage} 1`);
    const paint = deferred<void>();
    pdf.render.mockImplementationOnce(() => ({ promise: paint.promise, cancel: pdf.cancel }));
    await click(dictionaries[locale].pdf.next);
    expect(attach().disabled).toBe(true);
    await act(async () => attach().click());
    expect(container.querySelector(".ann-evidence .ann-chip")?.textContent).toContain(`${copy.evidencePage} 1`);
    await act(async () => paint.reject(new Error("Synthetic paint failure")));
    expect(attach().disabled).toBe(true);
    // Retry the original; the viewer returns to page 1 only after a new paint.
    await act(async () => [...container.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].pdf.retry)!.click());
    expect(attach().disabled).toBe(false);
    await click(dictionaries[locale].pdf.next);
    await act(async () => attach().click());
    expect(container.querySelector(".ann-evidence .ann-chip")?.textContent).toContain(`${copy.evidencePage} 2`);
  } finally {
    await act(async () => root.render(null)); client.clear();
  }
});

it.each(["ru", "kk"] as const)("workspace does not transfer an in-flight PDF gesture to another field (%s)", async (locale) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-form", "t-owner", "d-owner", "Synthetic", "A"], {
    task_id: "t-owner", document_id: "d-owner", schema: "contract_v1", mode: "blind", guideline_version: "ag-1",
    fields: ["customer", "contractor"].map((name) => ({ name, value_type: "party", scored: true })), labels: [], submitted: false, system: null,
  });
  client.setQueryData(["document", "d-owner"], { id: "d-owner", filename_original: "synthetic.pdf" });
  const focus = (name: string) => act(async () => container.querySelector<HTMLInputElement>(`[data-unit="${name}|"]`)!.focus());
  const fire = (el: Element, type: string) => act(async () => { el.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: type === "pointerdown" ? 50 : 150, clientY: type === "pointerdown" ? 80 : 200, button: 0 })); });
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, {
      taskId: "t-owner", documentId: "d-owner", annotator: "Synthetic", role: "A",
    })))));
    await focus("customer");
    const layer = container.querySelector<HTMLElement>('[data-testid="pdf-pick-layer"]')!;
    layer.getBoundingClientRect = () => ({ left: 0, top: 0, width: 600, height: 800, right: 600, bottom: 800, x: 0, y: 0, toJSON: () => ({}) });
    await fire(layer, "pointerdown");
    await focus("contractor");
    // Returning to the original field must not revive the cancelled gesture.
    await focus("customer");
    await fire(layer, "pointerup");
    expect(container.querySelector(".ann-evidence .ann-chip")?.textContent).toBe(annotationCopy(locale).evidenceNone);
    await fire(layer, "pointerdown");
    await fire(layer, "pointerup");
    expect(container.querySelector(".ann-evidence .ann-chip")?.textContent).toContain(annotationCopy(locale).evidenceBbox);
  } finally {
    await act(async () => root.render(null)); client.clear();
  }
});


it.each(["ru", "kk"] as const)("submitted workspace keeps PDF navigation without offering evidence picks (%s)", async (locale) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-form", "t-lock", "d-lock", "Synthetic", "A"], {
    task_id: "t-lock", document_id: "d-lock", schema: "contract_v1", mode: "blind", guideline_version: "ag-1",
    fields: [{ name: "customer", value_type: "party", scored: true }], labels: [], submitted: true, system: null,
  });
  client.setQueryData(["document", "d-lock"], { id: "d-lock", filename_original: "synthetic.pdf" });
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, {
      taskId: "t-lock", documentId: "d-lock", annotator: "Synthetic", role: "A",
    })))));
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 1`);
    expect(container.querySelector('[data-testid="pdf-pick-layer"]')).toBeNull();
    await click(dictionaries[locale].pdf.next);
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 2`);
  } finally {
    await act(async () => root.render(null)); client.clear();
  }
});


it.each(["ru", "kk"] as const)("actual dispute PDF navigation never submits the adjudication (%s)", async (locale) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["document", "d-navigation"], { id: "d-navigation", filename_original: "synthetic.pdf" });
  const send = vi.spyOn(annotationApi, "adjudicate").mockRejectedValue(new Error("Unexpected decision"));
  const dispute: Dispute = {
    unit: { document_id: "d-navigation", field_name: "contract_number", line_key: "" },
    a: { id: "label-a", document_id: "d-navigation", annotator: "Synthetic A", role: "A", field_name: "contract_number", line_key: "", flag: "value", raw_value: "SYNTHETIC-1", canonical_value: "SYNTHETIC-1", evidence: { page_no: 1 }, mode: "blind", guideline_version: "ag-1", rationale: null, comment: null, supersedes_id: null, submitted: true, created_at: "2026-11-11T10:00:00Z" },
    b: null,
  };
  const copy = annotationCopy(locale);
  const button = (text: string) => [...container.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === text)!;
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(DisputeCard, { taskId: "t-navigation", dispute, filename: "synthetic.pdf", adjudicator: "Synthetic arbiter" })))));
    await act(async () => button(copy.takeA).click());
    const rationale = container.querySelector<HTMLTextAreaElement>('[name="rationale"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(rationale, "Synthetic source verified");
      rationale.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => container.querySelector<HTMLButtonElement>(".ann-side button")!.click());
    expect(container.querySelector("form form")).toBeNull();
    const input = container.querySelector<HTMLInputElement>('[name="pdf-page"]')!;
    expect(input.disabled).toBe(false);
    input.value = "3";
    await act(async () => input.form!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(pageNumber()).toBe(`${dictionaries[locale].pdf.page} 3`);
    expect(send).not.toHaveBeenCalled();
    expect(rationale.value).toBe("Synthetic source verified");
    expect(button(copy.adjudicate).disabled).toBe(false);
  } finally {
    await act(async () => root.render(null)); client.clear();
  }
});
