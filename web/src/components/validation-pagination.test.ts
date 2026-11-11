// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import type { Finding, FindingsPage, ValidationRun } from "@/lib/api/types";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { ValidationPage } from "./validation-page";
vi.mock("./providers", () => ({ useWorkspace: () => ({ projectId: "p", isPending: false, isError: false }) }));
const run: ValidationRun = { id: "run", project_id: "p", status: "completed", rules_version: "synthetic", counts: null, error: null, created_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:00:00Z" };
function finding(i: number): Finding {
  return { id: `f-${i}`, project_id: "p", validation_run_id: run.id, document_id: null, category: i % 2 ? "missing" : "future_category", severity: "warning", rule_id: "synthetic", subject_key: String(i), provenance: "rule", explanation: `Synthetic reason ${i}.`, expected: null, actual: null, details: {}, affected_fields: [], affected_lines: [], affected_field_ids: [], affected_boq_line_ids: [], evidence: [], status: "open", version: 1, previous_finding_id: null, created_at: run.created_at, updated_at: run.created_at, events: [] };
}
function page(offset = 0, count = 121): FindingsPage {
  return { run, items: Array.from({ length: Math.min(50, count - offset) }, (_, i) => finding(offset + i)), next_cursor: offset + 50 < count ? String(offset + 50) : null, counts: { total: count, by_category: { missing: Math.floor(count / 2), future_category: Math.ceil(count / 2) }, by_severity: { warning: count }, by_status: { open: count } } };
}
let root: Root, host: HTMLDivElement, client: QueryClient, locale: Locale;
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); }
async function show(findingId?: string) {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ValidationPage, { findingId }))))); await flush();
}
function buttons(label: string) { return [...host.querySelectorAll<HTMLButtonElement>("button")].filter((button) => button.textContent === label); }
async function click(label: string, twice = false) {
  const button = buttons(label)[0]; expect(button).toBeDefined();
  await act(async () => { button.click(); if (twice) button.click(); }); await flush();
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true); locale = "ru";
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } } });
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
  vi.spyOn(api, "findingsPage").mockImplementation(async (_id, options) => page(Number(options?.cursor ?? 0)));
  vi.spyOn(api, "findings").mockRejectedValue(new Error("Do not fetch all findings"));
  vi.spyOn(api, "finding").mockResolvedValue(finding(120));
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
describe.each(["ru", "kk"] as const)("%s bounded validation", (language) => {
  it.each([401, 403, 404])("hides cached later-page findings and filters after HTTP %s until successful retry", async (status) => {
    locale = language;
    const t = dictionaries[locale];
    await show(); await click(t.ui.nextPage);
    expect(host.querySelectorAll(".finding")).toHaveLength(50);
    vi.mocked(api.findingsPage).mockRejectedValue(new ApiError(status, { status, title: "Synthetic access failure" }));
    await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "page"] })); await flush();
    expect(host.querySelector(".finding")).toBeNull();
    expect(host.querySelector(".validation-run")).toBeNull();
    expect(host.querySelector('[name="finding_category"]')).toBeNull();
    expect(host.textContent).not.toContain("51–100");
    expect(host.textContent).not.toContain(t.validation.resultsRefreshUncertain);
    vi.mocked(api.findingsPage).mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic outage after refusal" }));
    await click(t.common.retry);
    expect(host.querySelector(".finding")).toBeNull();
    expect(host.querySelector('[name="finding_category"]')).toBeNull();
    vi.mocked(api.findingsPage).mockImplementation(async (_id, options) => page(Number(options?.cursor ?? 0)));
    await click(t.common.retry);
    expect(host.querySelectorAll(".finding")).toHaveLength(50);
    expect(host.textContent).toContain("51–100");
    expect(host.querySelector('[name="finding_category"]')).not.toBeNull();
  });
  it.each(["page", "filter"] as const)("retains an open decision after a failed %s refresh", async (mode) => {
    locale = language;
    const t = dictionaries[locale];
    await show();
    if (mode === "page") await click(t.ui.nextPage);
    else await filter("status", "open");
    vi.mocked(api.finding).mockResolvedValue(finding(mode === "page" ? 50 : 0));
    await click(t.validation.review);
    const comment = document.querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "Preserved paged draft");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    comment.focus();
    vi.mocked(api.findingsPage).mockRejectedValue(new Error("Synthetic page refresh failure"));
    await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "page"] })); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(comment.value).toBe("Preserved paged draft");
    expect(document.activeElement).toBe(comment);
    expect(host.textContent).toContain(t.validation.resultsRefreshUncertain);
    expect(buttons(t.ui.nextPage).every((button) => button.disabled)).toBe(true);
    vi.mocked(api.findingsPage).mockImplementation(async (_id, options) => page(Number(options?.cursor ?? 0)));
    await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "page"] })); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(comment.value).toBe("Preserved paged draft");
    expect(host.textContent).not.toContain(t.validation.resultsRefreshUncertain);
  });
  it("loads one page for 16865 findings independently of the complete field cache", async () => {
    locale = language; client.setQueryData(["findings", "p"], { ...page(), items: [finding(99999)] });
    vi.mocked(api.findingsPage).mockResolvedValue(page(0, 16865)); await show();
    expect(api.findingsPage).toHaveBeenCalledExactlyOnceWith("p", {}, expect.any(AbortSignal)); expect(api.findings).not.toHaveBeenCalled();
    expect(host.querySelectorAll(".finding")).toHaveLength(50); expect(host.textContent).not.toContain("Synthetic reason 99999.");
    expect(host.textContent).toContain("1–50 / 16\u00a0865");
    expect(host.textContent).toContain(dictionaries[locale].validation.pageCategories); expect(host.textContent).toContain("1–50");
    expect(buttons(dictionaries[locale].ui.previousPage).every((button) => button.disabled)).toBe(true);
    expect(client.getQueryData<FindingsPage>(["findings", "p"])?.items[0].id).toBe("f-99999");
  });
  it("moves focus to the loaded page when the navigation still owns it", async () => {
    locale = language;
    await show();
    let resolve!: (value: FindingsPage) => void;
    vi.mocked(api.findingsPage).mockReturnValueOnce(new Promise((yes) => { resolve = yes; }));
    buttons(dictionaries[locale].ui.nextPage)[0].focus();
    await click(dictionaries[locale].ui.nextPage);
    await act(async () => resolve(page(50)));
    await flush();
    expect(document.activeElement).toBe(host.querySelector('[role="region"]'));
    expect(host.textContent).toContain("51–100");
  });
  it.each(["success", "error"] as const)("preserves focus moved to a filter before a delayed %s", async (outcome) => {
    locale = language;
    await show();
    let resolve!: (value: FindingsPage) => void;
    let reject!: (error: Error) => void;
    vi.mocked(api.findingsPage).mockReturnValueOnce(new Promise((yes, no) => { resolve = yes; reject = no; }));
    buttons(dictionaries[locale].ui.nextPage)[0].focus();
    await click(dictionaries[locale].ui.nextPage);
    const category = host.querySelector<HTMLSelectElement>('select[name="finding_category"]')!;
    category.focus();
    await act(async () => {
      if (outcome === "success") resolve(page(50));
      else reject(new Error("Synthetic delayed read failure"));
    });
    await flush();
    expect(document.activeElement).toBe(category);
    if (outcome === "success") expect(host.textContent).toContain("51–100");
    else expect(host.querySelector('[role="alert"]')).not.toBeNull();
  });
  it("traverses every item with pinned cursors, bounded cards, rapid-click fencing and focus", async () => {
    locale = language; await show(); const seen: string[] = [];
    for (let i = 0; i < 3; i++) {
      const cards = [...host.querySelectorAll(".finding")]; expect(cards.length).toBeLessThanOrEqual(50);
      seen.push(...cards.map((card) => card.textContent!.match(/Synthetic reason \d+\./)![0]));
      if (i < 2) await click(dictionaries[locale].ui.nextPage, true);
    }
    expect(new Set(seen).size).toBe(121); expect(seen).toHaveLength(121); expect(host.textContent).toContain("101–121");
    expect(buttons(dictionaries[locale].ui.nextPage).every((button) => button.disabled)).toBe(true);
    expect(api.findingsPage).toHaveBeenCalledTimes(3);
    expect(api.findingsPage).toHaveBeenNthCalledWith(2, "p", { cursor: "50", run_id: "run" }, expect.any(AbortSignal));
    expect(api.findingsPage).toHaveBeenNthCalledWith(3, "p", { cursor: "100", run_id: "run" }, expect.any(AbortSignal));
    expect(document.activeElement).toBe(host.querySelector('[role="region"]'));
    await click(dictionaries[locale].ui.previousPage); expect(host.textContent).toContain("51–100");
    await click(dictionaries[locale].ui.previousPage); expect(host.textContent).toContain("1–50");
  });
});
it("resets to the first page after a new run", async () => {
  await show(); await click(dictionaries.ru.ui.nextPage);
  vi.mocked(api.findingsPage).mockResolvedValue({ ...page(0, 1), run: { ...run, id: "new-run" } });
  await act(async () => { await client.invalidateQueries({ queryKey: ["findings", "p"] }); }); await flush();
  expect(host.textContent).toContain("new-run"); expect(host.querySelectorAll(".finding")).toHaveLength(1);
  expect(buttons(dictionaries.ru.ui.nextPage)).toHaveLength(0);
});
it("locks loading navigation and retries the same cursor after a failed read", async () => {
  await show(); let reject!: (error: Error) => void;
  vi.mocked(api.findingsPage).mockReturnValueOnce(new Promise((_resolve, no) => { reject = no; }));
  await click(dictionaries.ru.ui.nextPage); expect(host.querySelectorAll(".finding")).toHaveLength(0);
  expect(buttons(dictionaries.ru.ui.nextPage).every((button) => button.disabled)).toBe(true);
  await act(async () => reject(new Error("Synthetic offline"))); await flush(); expect(host.querySelector('[role="alert"]')).not.toBeNull();
  await click(dictionaries.ru.common.retry); expect(api.findingsPage).toHaveBeenLastCalledWith("p", { cursor: "50", run_id: "run" }, expect.any(AbortSignal));
  expect(host.querySelectorAll(".finding")).toHaveLength(50);
  expect(host.textContent).not.toContain(dictionaries.ru.validation.resultsRefreshUncertain);
  expect(document.activeElement).toBe(host.querySelector('[role="region"]'));
});
it.each(["ru", "kk"] as const)("retains cached page and retry focus in %s", async (language) => {
  locale = language;
  const t = dictionaries[locale];
  await show(); await click(t.ui.nextPage);
  const card = host.querySelector(".finding");
  vi.mocked(api.findingsPage).mockRejectedValue(new Error("Synthetic cached page failure"));
  await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "page"] })); await flush();
  expect(host.querySelector(".finding")).toBe(card);
  expect(host.textContent).toContain("51–100 / 121");
  vi.mocked(api.findingsPage).mockResolvedValue(page(50));
  await click(t.common.retry);
  expect(api.findingsPage).toHaveBeenLastCalledWith("p", { cursor: "50", run_id: "run" }, expect.any(AbortSignal));
  expect(host.querySelector(".finding")).toBe(card);
  expect(host.textContent).not.toContain(t.validation.resultsRefreshUncertain);
  expect(document.activeElement).toBe(host.querySelector('[role="region"]'));
});
it("rejects another run instead of displaying its rows", async () => {
  await show(); vi.mocked(api.findingsPage).mockResolvedValue({ ...page(50), run: { ...run, id: "foreign-run" } });
  await click(dictionaries.ru.ui.nextPage); expect(host.querySelector('[role="alert"]')).not.toBeNull(); expect(host.querySelectorAll(".finding")).toHaveLength(0);
});
it("stops cyclic cursors and permits going back", async () => {
  await show(); vi.mocked(api.findingsPage).mockResolvedValue({ ...page(50), next_cursor: "50" }); await click(dictionaries.ru.ui.nextPage);
  expect(host.textContent).toContain(dictionaries.ru.validation.paginationError);
  expect(buttons(dictionaries.ru.ui.nextPage).every((button) => button.disabled)).toBe(true);
  await click(dictionaries.ru.ui.previousPage); expect(host.textContent).toContain("1–50");
});
it("resolves a deep link beyond page one with two GETs", async () => {
  await show("f-120"); expect(api.finding).toHaveBeenCalledExactlyOnceWith("f-120", expect.any(AbortSignal)); expect(api.findingsPage).toHaveBeenCalledExactlyOnceWith("p", {}, expect.any(AbortSignal));
  expect(host.querySelectorAll(".finding")).toHaveLength(1); expect(host.textContent).toContain("Synthetic reason 120.");
});
it.each(["project", "run", "missing"])("hides linked findings with %s mismatch", async (kind) => {
  if (kind === "missing") vi.mocked(api.finding).mockRejectedValue(new ApiError(404, { status: 404, title: "Missing" }));
  else vi.mocked(api.finding).mockResolvedValue({ ...finding(120), ...(kind === "project" ? { project_id: "foreign" } : { validation_run_id: "historical-run" }) });
  await show("f-120"); expect(host.querySelectorAll(".finding")).toHaveLength(0); expect(host.textContent).toContain("Замечание не найдено");
  expect(host.textContent).not.toContain(dictionaries.ru.validation.noFindings);
});

async function filter(name: string, value: string) {
  const select = host.querySelector<HTMLSelectElement>(`select[name="finding_${name}"]`)!;
  await act(async () => { select.value = value; select.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush();
}
describe.each(["ru", "kk"] as const)("%s whole-run filters", (language) => {
  it("requests matches beyond the initial 50, pins filters across pages and resets cursors", async () => {
    locale = language;
    vi.mocked(api.findingsPage).mockImplementation(async (_id, options) => {
      const result = page();
      if (!options?.category) return result;
      return { ...result, items: [finding(options.cursor ? 111 : 110)], next_cursor: options.cursor ? null : "filtered-next" };
    });
    await show(); await click(dictionaries[locale].ui.nextPage);
    await filter("category", "missing");
    expect(api.findingsPage).toHaveBeenLastCalledWith("p", { run_id: "run", category: "missing" }, expect.any(AbortSignal));
    expect(host.querySelectorAll(".finding")).toHaveLength(1);
    expect(host.textContent).toContain("Synthetic reason 110.");
    expect(host.textContent).toContain(dictionaries[locale].validation.filterHelp);
    expect(host.textContent).not.toContain(" / 121");
    await click(dictionaries[locale].ui.nextPage);
    expect(api.findingsPage).toHaveBeenLastCalledWith("p", { run_id: "run", category: "missing", cursor: "filtered-next" }, expect.any(AbortSignal));
    expect(host.textContent).toContain("Synthetic reason 111.");
    await filter("severity", "warning");
    expect(api.findingsPage).toHaveBeenLastCalledWith("p", { run_id: "run", category: "missing", severity: "warning" }, expect.any(AbortSignal));
    expect(host.textContent).toContain("Synthetic reason 110.");
    await click(dictionaries[locale].validation.filterReset);
    expect(host.querySelectorAll(".finding")).toHaveLength(50);
    expect(host.textContent).toContain("1–50 / 121");
  });
  it("returns keyboard focus to the first filter after removing the reset button", async () => {
    locale = language;
    await show();
    await filter("status", "open");
    const reset = buttons(dictionaries[locale].validation.filterReset)[0];
    reset.focus();
    expect(document.activeElement).toBe(reset);
    await click(dictionaries[locale].validation.filterReset);
    expect(buttons(dictionaries[locale].validation.filterReset)).toHaveLength(0);
    expect(document.activeElement).toBe(host.querySelector('select[name="finding_category"]'));
    expect(host.querySelectorAll(".finding")).toHaveLength(50);
  });
  it("keeps empty matches distinct from no findings and preserves global counts", async () => {
    locale = language;
    vi.mocked(api.findingsPage).mockImplementation(async (_id, options) => ({ ...page(), ...(options?.status ? { items: [], next_cursor: null } : {}) }));
    await show(); await filter("status", "open");
    expect(host.querySelectorAll(".finding")).toHaveLength(0);
    expect(host.textContent).toContain(dictionaries[locale].validation.filterEmpty);
    expect(host.textContent).toContain("121");
    expect(host.textContent).not.toContain(dictionaries[locale].validation.noFindings);
    expect(host.querySelectorAll('select[name^="finding_"]')).toHaveLength(3);
    for (const select of host.querySelectorAll("select")) expect(select.closest("label")?.textContent).toBeTruthy();
  });
  it("cancels an obsolete filter request and never shows its late rows", async () => {
    locale = language;
    let resolve!: (value: FindingsPage) => void;
    let signal: AbortSignal | undefined;
    vi.mocked(api.findingsPage).mockImplementation(async (_id, options, requestSignal) => {
      if (options?.category && !options.status) {
        signal = requestSignal;
        return new Promise((yes) => { resolve = yes; });
      }
      return { ...page(), items: [finding(options?.status ? 222 : 0)], next_cursor: null };
    });
    await show(); await filter("category", "missing");
    await filter("status", "open");
    expect(signal?.aborted).toBe(true);
    await act(async () => resolve({ ...page(), items: [finding(999)] })); await flush();
    expect(host.textContent).toContain("Synthetic reason 222.");
    expect(host.textContent).not.toContain("Synthetic reason 999.");
  });
});

// Leaving a deep link must stop both reads, including the gap between them.
it("cancels the first read and never starts detail after leaving a deep link", async () => {
  let finish!: (value: FindingsPage) => void;
  let signal: AbortSignal | undefined;
  vi.mocked(api.findingsPage).mockImplementationOnce((_id, _options, requestSignal) => {
    signal = requestSignal;
    return new Promise((resolve) => { finish = resolve; });
  });
  await show("f-120");
  await show();
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(page())); await flush();
  expect(api.finding).not.toHaveBeenCalled();
  expect(host.querySelectorAll(".finding")).toHaveLength(50);
  expect(client.getQueryData(["findings", "p", "linked", "f-120"])).toBeUndefined();
});
it("cancels an in-flight detail read when the selected finding changes", async () => {
  let finish!: (value: Finding) => void;
  let signal: AbortSignal | undefined;
  vi.mocked(api.finding).mockImplementationOnce((_id, requestSignal) => {
    signal = requestSignal;
    return new Promise((resolve) => { finish = resolve; });
  }).mockResolvedValueOnce(finding(119));
  await show("f-120");
  await show("f-119");
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(finding(120))); await flush();
  expect(host.textContent).toContain("Synthetic reason 119.");
  expect(host.textContent).not.toContain("Synthetic reason 120.");
  expect(client.getQueryData(["findings", "p", "linked", "f-120"])).toBeUndefined();
});
