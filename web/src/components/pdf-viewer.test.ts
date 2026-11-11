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
  it("reports the current page after navigation", async () => {
    const onPageChange = vi.fn();
    await show({ evidence: undefined, onPick: vi.fn(), onPageChange });
    expect(onPageChange).toHaveBeenLastCalledWith(1);
    await click(dictionaries.ru.pdf.next);
    expect(onPageChange).toHaveBeenLastCalledWith(2);
  });
});
