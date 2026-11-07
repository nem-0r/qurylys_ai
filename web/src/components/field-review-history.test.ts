// @vitest-environment jsdom
import { apiErrorCopy } from "@/lib/api-error-copy";
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { api } from "@/lib/api/client";
import type { CursorPage, ExtractedField, Review } from "@/lib/api/types";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { FieldCard } from "./field-card";

function review(seq: number): Review {
  return { id: `review-${seq}`, field_id: "field", seq, action: "correct", corrected_value: `9007199254740993.${String(seq).padStart(2, "0")}`, resulting_value: null, reason_code: "wrong_value", comment: `Synthetic decision ${seq} <script>`, reviewer: "local", created_at: "2026-01-01T00:00:00Z" };
}
const field: ExtractedField = {
  id: "field", field_name: "total_amount", value_type: "decimal", raw_value: "1", normalized_value: "1", current_value: "2", candidate_value: null,
  review_seq: 23, reviews_truncated: true, reviews: Array.from({ length: 20 }, (_, i) => review(i + 4)), method: "rule", rule_id: null,
  uncalibrated_confidence: null, evidence_status: "not_found", evidence: [], validation_status: "unchecked",
};
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>((yes) => { resolve = yes; }); return { promise, resolve }; }
let root: Root, container: HTMLDivElement, client: QueryClient, page: MockInstance<typeof api.fieldReviewsPage>;
async function show(value = field, documentId = "doc", locale: Locale = "ru") {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(FieldCard, { field: value, documentId, active: false, onSource() {} })))));
}
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); }); }
async function open() {
  await act(async () => { const details = container.querySelector("details")!; details.open = true; details.dispatchEvent(new Event("toggle", { bubbles: true })); });
  await flush();
}
function items() { return [...container.querySelectorAll("details li")]; }
async function click(text: string) {
  const button = [...container.querySelectorAll("details button")].find((node) => node.textContent === text) as HTMLButtonElement | undefined;
  if (!button) throw new Error(`Missing history button: ${text}`);
  await act(async () => button.click()); await flush();
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  page = vi.spyOn(api, "fieldReviewsPage").mockResolvedValue({ items: [review(23), review(22)], next_cursor: "older+/=" });
  container = document.createElement("div"); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); container.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("Analyzer full field history", () => {
  it("shows the total decision sequence instead of claiming the inline cap is the total", async () => {
    await show(); expect(container.querySelector("summary")!.textContent).toContain("(23)"); expect(page).not.toHaveBeenCalled();
  });
  it("loads lazily on expansion, newest first, with the snapshot sequence and exact corrected decimals", async () => {
    await show(); await open();
    expect(page).toHaveBeenCalledTimes(1);
    expect(page.mock.calls[0].slice(0, 3)).toEqual(["doc", "field", null]);
    expect(items()).toHaveLength(20);
    expect(items()[0].textContent).toContain("Synthetic decision 23 <script>");
    expect(items()[0].textContent).toContain("9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,23");
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("ol")!.reversed).toBe(true);
    expect(container.querySelector("ol")!.start).toBe(23);
  });
  it.each(["ru", "kk"] as const)("loads older cursor pages without dropping, reordering or duplicating decisions in %s", async (locale) => {
    page.mockResolvedValueOnce({ items: Array.from({ length: 20 }, (_, i) => review(23 - i)), next_cursor: "older+/=" })
      .mockResolvedValueOnce({ items: [review(4), review(3), review(2), review(1)], next_cursor: null });
    await show(field, "doc", locale); await open();
    await click(dictionaries[locale].analyzer.olderReviews);
    expect(page.mock.calls[1].slice(0, 3)).toEqual(["doc", "field", "older+/="]);
    expect(items()).toHaveLength(23);
    expect(items().at(-1)!.textContent).toContain("Synthetic decision 1 <script>");
    expect(container.querySelector("details")!.textContent).toContain(dictionaries[locale].analyzer.historyLoaded);
    expect([...container.querySelectorAll("details button")].some((node) => node.textContent === dictionaries[locale].analyzer.olderReviews)).toBe(false);
  });
  it("renders complete inline histories newest first without a network request", async () => {
    await show({ ...field, review_seq: 2, reviews_truncated: false, reviews: [review(1), review(2)] }); await open();
    expect(page).not.toHaveBeenCalled(); expect(items()[0].textContent).toContain("Synthetic decision 2 <script>");
  });
  it.each(["ru", "kk"] as const)("keeps keyboard focus in history when the final older page removes its button in %s", async (locale) => {
    page.mockResolvedValueOnce({ items: field.reviews, next_cursor: "older" })
      .mockResolvedValueOnce({ items: [review(3), review(2), review(1)], next_cursor: null });
    await show(field, "doc", locale); await open();
    const button = container.querySelector<HTMLButtonElement>("details button")!;
    button.focus();
    await click(dictionaries[locale].analyzer.olderReviews);
    expect(items()).toHaveLength(23);
    expect(document.activeElement).toBe(container.querySelector("details ol"));
  });
  it("does not steal focus if the user leaves history while an older page is loading", async () => {
    const pending = deferred<CursorPage<Review>>();
    page.mockResolvedValueOnce({ items: field.reviews, next_cursor: "older" }).mockReturnValueOnce(pending.promise);
    await show(); await open();
    container.querySelector<HTMLButtonElement>("details button")!.focus();
    await click(dictionaries.ru.analyzer.olderReviews);
    const summary = container.querySelector("summary")!;
    summary.focus();
    await act(async () => pending.resolve({ items: [review(3), review(2), review(1)], next_cursor: null })); await flush();
    expect(document.activeElement).toBe(summary);
  });
  it.each(["ru", "kk"] as const)("restores focus after keyboard retry completes the history in %s", async (locale) => {
    page.mockResolvedValueOnce({ items: field.reviews, next_cursor: "older" })
      .mockRejectedValueOnce(new Error("Offline"))
      .mockResolvedValueOnce({ items: [review(3), review(2), review(1)], next_cursor: null });
    await show(field, "doc", locale); await open();
    await click(dictionaries[locale].analyzer.olderReviews);
    container.querySelector<HTMLButtonElement>("details button")!.focus();
    await click(dictionaries[locale].common.retry);
    expect(items()).toHaveLength(23);
    expect(document.activeElement).toBe(container.querySelector("details ol"));
  });
  it.each(["ru", "kk"] as const)("preserves moved focus while a keyboard retry completes in %s", async (locale) => {
    const pending = deferred<CursorPage<Review>>();
    page.mockRejectedValueOnce(new Error("Offline")).mockReturnValueOnce(pending.promise);
    await show(field, "doc", locale); await open();
    container.querySelector<HTMLButtonElement>("details button")!.focus();
    await click(dictionaries[locale].common.retry);
    const summary = container.querySelector("summary")!;
    summary.focus();
    await act(async () => pending.resolve({ items: Array.from({ length: 23 }, (_, i) => review(23 - i)), next_cursor: null })); await flush();
    expect(items()).toHaveLength(23);
    expect(document.activeElement).toBe(summary);
  });
  it("loads missing legacy history when the API omitted reviews_truncated", async () => {
    await show({ ...field, reviews_truncated: undefined }); await open(); expect(page).toHaveBeenCalledTimes(1);
  });
  it("keeps embedded history during initial loading and loaded decisions after a failed older page", async () => {
    const pending = deferred<CursorPage<Review>>(); page.mockReturnValueOnce(pending.promise).mockRejectedValueOnce(new Error("History unavailable"));
    await show(); await open(); expect(items()).toHaveLength(20);
    expect(container.querySelector('[role="status"]')!.textContent).toContain(dictionaries.ru.common.loading);
    await act(async () => pending.resolve({ items: [review(23)], next_cursor: "next" })); await flush();
    await click(dictionaries.ru.analyzer.olderReviews);
    expect(items()).toHaveLength(20); expect(container.querySelector('[role="alert"]')!.textContent).toContain(apiErrorCopy(undefined, "ru"));
    page.mockResolvedValueOnce({ items: [review(22)], next_cursor: null }); await click(dictionaries.ru.common.retry);
    expect(page.mock.calls[2][2]).toBe("next"); expect(items()).toHaveLength(20);
  });
  it("retries the first failed page without silently showing an empty history", async () => {
    page.mockRejectedValueOnce(new Error("Offline")); await show(); await open();
    expect(items()).toHaveLength(20); expect(container.querySelector('[role="alert"]')!.textContent).toContain(apiErrorCopy(undefined, "ru"));
    await click(dictionaries.ru.common.retry); expect(page).toHaveBeenCalledTimes(2); expect(items()).toHaveLength(20);
  });
  it("keeps loaded pages on locale change and collapse/reopen", async () => {
    await show(); await open(); await show({ ...field, reviews: structuredClone(field.reviews) }, "doc", "kk");
    await act(async () => { container.querySelector("details")!.open = false; }); await flush(); await open();
    expect(page).toHaveBeenCalledTimes(1); expect(items()).toHaveLength(20);
    expect(container.querySelector("summary")!.textContent).toContain(dictionaries.kk.analyzer.history);
  });
  it("does not issue competing requests for rapid older-page clicks and keeps existing entries while waiting", async () => {
    const pending = deferred<CursorPage<Review>>();
    page.mockResolvedValueOnce({ items: [review(23)], next_cursor: "next" }).mockReturnValueOnce(pending.promise);
    await show(); await open();
    const button = container.querySelector<HTMLButtonElement>("details button")!;
    await act(async () => { button.click(); button.click(); }); await flush();
    expect(page).toHaveBeenCalledTimes(2); expect(button.disabled).toBe(true); expect(items()).toHaveLength(20);
    await act(async () => pending.resolve({ items: [review(22)], next_cursor: null })); await flush();
    expect(items()).toHaveLength(20);
  });
  it.each(["ru", "kk"] as const)("preserves known snapshot decisions while concurrent newer pages are excluded in %s", async (locale) => {
    page.mockResolvedValueOnce({ items: [review(25), review(24)], next_cursor: "older" })
      .mockResolvedValueOnce({ items: [review(23), review(3), review(2), review(1)], next_cursor: null });
    await show(field, "doc", locale); await open();
    expect(items()).toHaveLength(20);
    expect(items()[0].textContent).toContain("Synthetic decision 23 <script>");
    expect(items().some((item) => item.textContent?.includes("Synthetic decision 24 <script>"))).toBe(false);
    await click(dictionaries[locale].analyzer.olderReviews);
    expect(items()).toHaveLength(23);
    expect(container.querySelector("details")!.textContent).not.toContain(dictionaries[locale].analyzer.historyIncomplete);
  });
  it("retains known history when a page contains only decisions newer than the snapshot", async () => {
    page.mockResolvedValueOnce({ items: [review(24)], next_cursor: "older" });
    await show(); await open();
    expect(items()).toHaveLength(20);
    expect(container.querySelector("details")!.textContent).not.toContain(dictionaries.ru.analyzer.noHistory);
    expect(container.querySelector("details button")!.textContent).toBe(dictionaries.ru.analyzer.olderReviews);
  });
  it("isolates delayed pages across document navigation", async () => {
    const pending = deferred<CursorPage<Review>>(); page.mockReturnValueOnce(pending.promise);
    await show(); await open(); await show({ ...field, review_seq: 0, reviews: [], reviews_truncated: false }, "another-doc");
    await act(async () => pending.resolve({ items: [review(23)], next_cursor: null })); await flush();
    expect(items()).toHaveLength(0); expect(container.querySelector("details")!.textContent).not.toContain("Synthetic decision");
  });
  it("starts a new snapshot after a field refresh and ignores a delayed old page", async () => {
    const pending = deferred<CursorPage<Review>>(); page.mockReturnValueOnce(pending.promise);
    await show(); await open(); await show({ ...field, review_seq: 24, reviews: [review(24)] }); await flush();
    await act(async () => pending.resolve({ items: [review(1)], next_cursor: null })); await flush();
    expect(page).toHaveBeenCalledTimes(2); expect(container.querySelector("summary")!.textContent).toContain("(24)");
    expect(items().some((node) => node.textContent?.includes("Synthetic decision 1 <script>"))).toBe(false);
  });
  it("excludes new server decisions beyond the displayed field snapshot", async () => {
    page.mockResolvedValueOnce({ items: [review(24), review(23)], next_cursor: null }); await show(); await open();
    expect(items()).toHaveLength(20); expect(items()[0].textContent).toContain("Synthetic decision 23 <script>");
    expect(container.querySelector("details")!.textContent).toContain(dictionaries.ru.analyzer.historyIncomplete);
  });
  it("stops a repeated cursor with a visible pagination error and preserves the previous page", async () => {
    page.mockResolvedValueOnce({ items: [review(23)], next_cursor: "again" }).mockResolvedValueOnce({ items: [review(22)], next_cursor: "again" });
    await show(); await open(); await click(dictionaries.ru.analyzer.olderReviews);
    expect(items()).toHaveLength(20); expect(container.querySelector('[role="alert"]')).not.toBeNull();
  });
});
