// @vitest-environment jsdom
import { apiErrorCopy } from "@/lib/api-error-copy";
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { api, ApiError } from "@/lib/api/client";
import type { Finding, FindingsPage, ValidationRun } from "@/lib/api/types";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { ValidationPage } from "./validation-page";
import { FindingCard } from "./finding-card";

const workspace = vi.hoisted(() => ({ projectId: "p", isPending: false, isError: false, refetch: vi.fn() }));
vi.mock("./providers", () => ({ useWorkspace: () => workspace }));
const run: ValidationRun = { id: "run", project_id: "p", status: "completed", rules_version: "synthetic", counts: null, error: null, created_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:00:00Z" };
const finding: Finding = { id: "f", project_id: "p", validation_run_id: run.id, document_id: null, category: "missing", severity: "warning", rule_id: "synthetic", subject_key: "synthetic", provenance: "rule", explanation: "Synthetic finding", expected: null, actual: null, details: {}, affected_fields: [], affected_lines: [], affected_field_ids: [], affected_boq_line_ids: [], evidence: [], status: "open", version: 1, previous_finding_id: null, created_at: run.created_at, updated_at: run.created_at, events: [] };
const page: FindingsPage = { run, items: [finding], next_cursor: null, counts: { total: 1, by_category: { missing: 1 }, by_severity: { warning: 1 }, by_status: { open: 1 } } };
const updated: Finding = { ...finding, status: "confirmed", version: 2 };
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
let root: Root, host: HTMLDivElement, client: QueryClient;
async function show(child: ReactNode = createElement(ValidationPage), locale: Locale = "ru") {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, child))));
}
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 15)); }); }
function button(text: string) {
  const element = [...document.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === text);
  if (!element) throw new Error(`Missing button: ${text}`);
  return element;
}
function submit() { document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }
async function openFinding() {
  await show(createElement(FindingCard, { finding }));
  await act(async () => button(dictionaries.ru.validation.review).click()); await flush();
}
function captureDialog(state: string, locale: Locale) {
  const dialog = document.querySelector('[role="dialog"]');
  expect(dialog).not.toBeNull();
  if (process.env.WEB_STATUS_EVIDENCE !== "true") return;
  const target = ".smoke/validation-actions";
  mkdirSync(target, { recursive: true });
  const css = readFileSync("src/app/globals.css", "utf8").replace('@import "tailwindcss";', "");
  for (const theme of ["light", "dark"]) {
    writeFileSync(`${target}/${state}-${locale}-${theme}.html`, `<!doctype html><html lang="${locale}" data-theme="${theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Synthetic finding ${state}</title><style>${css}</style></head><body><div class="notice">Synthetic mounted DOM snapshot · No pixel/layout verification</div>${dialog!.outerHTML}</body></html>`);
  }
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  workspace.projectId = "p";
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } } });
  client.setQueryData(["findings", "p"], page);
  client.setQueryData(["findings", "p", "list"], page);
  client.setQueryData(["finding", finding.id], finding);
  vi.spyOn(api, "findingsPage").mockResolvedValue(page);
  vi.spyOn(api, "finding").mockResolvedValue(finding);
  vi.spyOn(api, "validate").mockResolvedValue(run);
  vi.spyOn(api, "updateFinding").mockResolvedValue(updated);
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); host.remove();
  vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe("validation snapshot refresh", () => {
  it.each([401, 403, 404])("hides the cached project snapshot after HTTP %s and fences validation until successful retry", async (status) => {
    for (const locale of ["ru", "kk"] as const) {
      const t = dictionaries[locale];
      await act(async () => client.setQueryData(["findings", "p", "list"], page));
      await show(createElement(ValidationPage), locale);
      expect(host.querySelector(".finding")).not.toBeNull();
      vi.mocked(api.findingsPage).mockRejectedValue(new ApiError(status, { status, title: "Synthetic access failure" }));
      await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "list"], exact: true })); await flush();
      expect(host.querySelector(".finding")).toBeNull();
      expect(host.querySelector(".validation-run")).toBeNull();
      expect(host.querySelector('[name="finding_category"]')).toBeNull();
      expect(host.textContent).toContain(apiErrorCopy({ status, title: "Synthetic access failure" }, locale));
      expect(host.textContent).not.toContain(t.validation.resultsRefreshUncertain);
      expect(button(t.validation.start).disabled).toBe(true);
      await act(async () => button(t.validation.start).click());
      expect(api.validate).not.toHaveBeenCalled();
      vi.mocked(api.findingsPage).mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic outage after refusal" }));
      await act(async () => button(t.common.retry).click()); await flush();
      expect(host.querySelector(".finding")).toBeNull();
      expect(button(t.validation.start).disabled).toBe(true);
      vi.mocked(api.findingsPage).mockResolvedValue(page);
      await act(async () => button(t.common.retry).click()); await flush();
      expect(host.querySelector(".finding")).not.toBeNull();
      expect(button(t.validation.start).disabled).toBe(false);
    }
  });
  it.each([401, 403])("hides a cached deep-linked finding after its own GET returns HTTP %s", async (status) => {
    const key = ["findings", "p", "linked", finding.id];
    client.setQueryData(key, page);
    await show(createElement(ValidationPage, { findingId: finding.id }));
    vi.mocked(api.finding).mockRejectedValue(new ApiError(status, { status, title: "Synthetic access failure" }));
    await act(async () => client.refetchQueries({ queryKey: key, exact: true })); await flush();
    expect(host.querySelector(".finding")).toBeNull();
    expect(host.querySelector(".validation-run")).toBeNull();
    expect(button(dictionaries.ru.validation.start).disabled).toBe(true);
    vi.mocked(api.finding).mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic outage after refusal" }));
    await act(async () => button(dictionaries.ru.common.retry).click()); await flush();
    expect(host.querySelector(".finding")).toBeNull();
    expect(button(dictionaries.ru.validation.start).disabled).toBe(true);
    vi.mocked(api.finding).mockResolvedValue(finding);
    await act(async () => button(dictionaries.ru.common.retry).click()); await flush();
    expect(host.querySelector(".finding")).not.toBeNull();
  });
  it.each(["ru", "kk"] as const)("retains filters on retry and resets them only for a new run in %s", async (locale) => {
    const t = dictionaries[locale];
    await show(createElement(ValidationPage), locale);
    const category = host.querySelector<HTMLSelectElement>('[name="finding_category"]')!;
    await act(async () => { category.value = "missing"; category.dispatchEvent(new Event("change", { bubbles: true })); }); await flush();
    category.focus();
    vi.mocked(api.findingsPage).mockRejectedValue(new Error("Synthetic list read failure"));
    await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "list"], exact: true })); await flush();
    expect(document.activeElement).toBe(category);
    vi.mocked(api.findingsPage).mockResolvedValue(page);
    await act(async () => button(t.common.retry).click()); await flush();
    expect(host.querySelector('[name="finding_category"]')).toBe(category);
    expect(category.value).toBe("missing");
    expect(document.activeElement?.getAttribute("aria-label")).toBe(t.validation.title);
    await act(async () => client.setQueryData(["findings", "p", "list"], { ...page, run: { ...run, id: "new-run" } })); await flush();
    expect(host.querySelector('[name="finding_category"]')).not.toBe(category);
    expect(host.querySelector<HTMLSelectElement>('[name="finding_category"]')!.value).toBe("");
  });
  it.each(["ru", "kk"] as const)("retains filters and an open decision draft after a failed list GET in %s", async (locale) => {
    const t = dictionaries[locale];
    await show(createElement(ValidationPage), locale);
    const category = host.querySelector<HTMLSelectElement>('[name="finding_category"]')!;
    await act(async () => {
      category.value = "missing";
      category.dispatchEvent(new Event("change", { bubbles: true }));
    }); await flush();
    await act(async () => button(t.validation.review).click()); await flush();
    const comment = document.querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "Retained list draft");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    comment.focus();
    vi.mocked(api.findingsPage).mockRejectedValue(new Error("Synthetic list read failure"));
    await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "list"], exact: true })); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(document.activeElement).toBe(comment);
    expect(comment.value).toBe("Retained list draft");
    expect(host.querySelector('[name="finding_category"]')).toBe(category);
    expect(category.value).toBe("missing");
    expect(host.textContent).toContain(locale === "kk" ? "Сақталған нәтижелер ескірген болуы мүмкін" : "Сохранённые результаты могут быть устаревшими");
    expect(api.updateFinding).not.toHaveBeenCalled();
    vi.mocked(api.findingsPage).mockResolvedValue(page);
    await act(async () => client.refetchQueries({ queryKey: ["findings", "p", "list"], exact: true })); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(comment.value).toBe("Retained list draft");
    expect(category.value).toBe("missing");
    expect(host.textContent).not.toContain(locale === "kk" ? "Сақталған нәтижелер ескірген болуы мүмкін" : "Сохранённые результаты могут быть устаревшими");
  });
});

describe("validation action lifecycle", () => {
  it("opens a linked finding in its own project even when the active workspace differs", async () => {
    const linked = { ...finding, id: "linked-finding", project_id: "linked-project", explanation: "Linked project reason" };
    vi.mocked(api.findingsPage).mockResolvedValue({ ...page, run: { ...run, project_id: linked.project_id }, items: [linked, { ...finding, explanation: "Unrelated reason" }] });
    vi.mocked(api.finding).mockResolvedValue(linked);
    await show(createElement(ValidationPage, { projectId: linked.project_id, findingId: linked.id })); await flush();
    expect(api.findingsPage).toHaveBeenCalledWith(linked.project_id, {}, expect.any(AbortSignal));
    expect(host.textContent).toContain("Linked project reason");
    expect(host.textContent).not.toContain("Unrelated reason");
  });
  it("sends one validation POST for rapid clicks before React renders pending state", async () => {
    const response = deferred<ValidationRun>(); vi.mocked(api.validate).mockReturnValue(response.promise);
    await show(); const start = button(dictionaries.ru.validation.start);
    await act(async () => { start.click(); start.click(); }); await flush();
    expect(api.validate).toHaveBeenCalledExactlyOnceWith("p");
    expect(button(dictionaries.ru.validation.starting).disabled).toBe(true);
    await act(async () => response.resolve(run)); await flush();
  });
  it("retains the project lock after navigating away and back while the POST is pending", async () => {
    const response = deferred<ValidationRun>(); vi.mocked(api.validate).mockReturnValue(response.promise);
    await show(); await act(async () => button(dictionaries.ru.validation.start).click()); await flush();
    workspace.projectId = "other"; client.setQueryData(["findings", "other", "list"], { ...page, run: null, items: [] }); await show();
    expect(button(dictionaries.ru.validation.start).disabled).toBe(false);
    workspace.projectId = "p"; await show();
    expect(button(dictionaries.ru.validation.starting).disabled).toBe(true);
    await act(async () => response.resolve(run)); await flush();
    expect(api.validate).toHaveBeenCalledTimes(1);
    expect(button(dictionaries.ru.validation.start).disabled).toBe(false);
  });
  it("refreshes authoritative findings after a lost validation response without replaying the POST", async () => {
    vi.mocked(api.validate).mockRejectedValue(new Error("Synthetic response lost"));
    const current = { ...page, run: { ...run, id: "committed-run" } };
    vi.mocked(api.findingsPage).mockResolvedValue(current);
    await show(); await act(async () => button(dictionaries.ru.validation.start).click()); await flush();
    expect(api.findingsPage).toHaveBeenCalledExactlyOnceWith("p", {}, expect.any(AbortSignal));
    expect(host.textContent).toContain("committed-run");
    expect(host.textContent).toContain(apiErrorCopy(undefined, "ru"));
    expect(api.validate).toHaveBeenCalledTimes(1);
  });
  it("keeps start locked through the authoritative findings refresh", async () => {
    const refresh = deferred<FindingsPage>(); vi.mocked(api.findingsPage).mockReturnValue(refresh.promise);
    await show(); await act(async () => button(dictionaries.ru.validation.start).click()); await flush();
    expect(button(dictionaries.ru.validation.starting).disabled).toBe(true);
    await act(async () => refresh.resolve(page)); await flush();
    expect(button(dictionaries.ru.validation.start).disabled).toBe(false);
  });
  it("never retries validation POSTs from global mutation defaults", async () => {
    client.setDefaultOptions({ queries: { retry: false, staleTime: Infinity }, mutations: { retry: 1, retryDelay: 0 } });
    vi.mocked(api.validate).mockRejectedValue(new Error("Synthetic response lost"));
    await show(); await act(async () => button(dictionaries.ru.validation.start).click()); await flush();
    expect(api.validate).toHaveBeenCalledTimes(1);
  });
  it("prevents a new validation run while a finding decision is saving", async () => {
    const response = deferred<Finding>(); vi.mocked(api.updateFinding).mockReturnValue(response.promise);
    await show(); await act(async () => button(dictionaries.ru.validation.review).click()); await flush();
    await act(async () => { submit(); button(dictionaries.ru.validation.start).click(); }); await flush();
    expect(api.validate).not.toHaveBeenCalled();
    expect(button(dictionaries.ru.validation.start).disabled).toBe(true);
    await act(async () => response.resolve(updated)); await flush();
  });
  it("prevents a finding decision while a new validation run is in flight", async () => {
    const response = deferred<ValidationRun>(); vi.mocked(api.validate).mockReturnValue(response.promise);
    await show(); await act(async () => button(dictionaries.ru.validation.review).click()); await flush();
    await act(async () => { button(dictionaries.ru.validation.start).click(); submit(); }); await flush();
    expect(api.updateFinding).not.toHaveBeenCalled();
    expect(button(dictionaries.ru.validation.save).disabled).toBe(true);
    await act(async () => response.resolve(run)); await flush();
  });
});

describe("finding decision lifecycle", () => {
  it.each(["ru", "kk"] as const)("keeps the finding draft mounted when reconciliation fails in %s", async (locale) => {
    await openFinding();
    await show(createElement(FindingCard, { finding }), locale);
    const comment = document.querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "Draft before failed read");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    comment.focus();
    vi.mocked(api.finding).mockRejectedValueOnce(new Error("Synthetic read failure"));
    await act(async () => client.refetchQueries({ queryKey: ["finding", "f"], exact: true })); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(document.activeElement).toBe(comment);
    expect(comment.value).toBe("Draft before failed read");
    expect(button(dictionaries[locale].validation.save).disabled).toBe(true);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).not.toHaveBeenCalled();
    await act(async () => button(dictionaries[locale].common.retry).click()); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(document.activeElement).toBe(document.querySelector("form.finding-review"));
    expect(comment.value).toBe("Draft before failed read");
    expect(button(dictionaries[locale].validation.save).disabled).toBe(false);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledExactlyOnceWith("f", { status: "confirmed", expected_version: 1, comment: "Draft before failed read" });
  });
  it.each(["ru", "kk"] as const)("blocks an uncertain PATCH after failed readback until a new version is inspected in %s", async (locale) => {
    await openFinding();
    await show(createElement(FindingCard, { finding }), locale);
    const comment = document.querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "Uncertain draft");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    vi.mocked(api.updateFinding).mockRejectedValueOnce(new Error("Synthetic lost response"));
    vi.mocked(api.finding).mockRejectedValueOnce(new Error("Synthetic failed readback"));
    await act(async () => submit()); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(comment.value).toBe("Uncertain draft");
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(dictionaries[locale].validation.refreshUncertain);
    expect(button(dictionaries[locale].validation.save).disabled).toBe(true);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
    vi.mocked(api.finding).mockResolvedValueOnce(updated);
    await act(async () => button(dictionaries[locale].common.retry).click()); await flush();
    expect(document.querySelector("textarea")).toBe(comment);
    expect(comment.value).toBe("Uncertain draft");
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(dictionaries[locale].validation.draftChanged);
    expect(button(dictionaries[locale].validation.save).disabled).toBe(true);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("does not rebase a drafted decision onto a background finding version in %s", async (locale) => {
    await openFinding();
    await show(createElement(FindingCard, { finding }), locale);
    const comment = document.querySelector<HTMLTextAreaElement>('textarea[name="finding_comment"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "Synthetic draft about v1");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => client.setQueryData(["finding", "f"], updated)); await flush();
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain("v2");
    expect(comment.value).toBe("Synthetic draft about v1");
    expect(button(dictionaries[locale].validation.save).disabled).toBe(true);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).not.toHaveBeenCalled();
    const restart = button(locale === "kk" ? "Жаңа шешімді бастау" : "Начать новое решение");
    restart.focus();
    await act(async () => restart.click());
    expect(document.activeElement).toBe(document.querySelector("form.finding-review"));
    expect(document.querySelector<HTMLTextAreaElement>("textarea")!.value).toBe("");
    expect(button(dictionaries[locale].validation.save).disabled).toBe(false);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledExactlyOnceWith("f", { status: "open", expected_version: 2, comment: null });
  });
  it.each(["ru", "kk"] as const)("keeps a draft on an unchanged refresh and locale switch to %s", async (locale) => {
    await openFinding();
    const comment = document.querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "Same-version draft");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => client.refetchQueries({ queryKey: ["finding", "f"], exact: true })); await flush();
    await show(createElement(FindingCard, { finding }), locale);
    expect(document.querySelector<HTMLTextAreaElement>("textarea")!.value).toBe("Same-version draft");
    expect(button(dictionaries[locale].validation.save).disabled).toBe(false);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledExactlyOnceWith("f", { status: "confirmed", expected_version: 1, comment: "Same-version draft" });
  });
  it("sends one versioned PATCH for repeated submit events", async () => {
    const response = deferred<Finding>(); vi.mocked(api.updateFinding).mockReturnValue(response.promise);
    await openFinding(); await act(async () => { submit(); submit(); }); await flush();
    expect(api.updateFinding).toHaveBeenCalledExactlyOnceWith("f", { status: "confirmed", expected_version: 1, comment: null });
    expect(document.querySelector("form")?.getAttribute("aria-busy")).toBe("true");
    await act(async () => response.resolve(updated)); await flush();
  });
  it.each(["close", "escape"])("keeps the saving dialog open via %s", async (method) => {
    const response = deferred<Finding>(); vi.mocked(api.updateFinding).mockReturnValue(response.promise);
    await openFinding(); await act(async () => submit()); await flush();
    await act(async () => {
      if (method === "close") document.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.common.close}"]`)!.click();
      else document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(document.querySelector('[role="dialog"]')).not.toBeNull();
    await act(async () => response.resolve(updated)); await flush();
    expect(document.querySelector('[role="dialog"]')).toBeNull();
  });
  it("blocks dismissal in the same event batch as submitting", async () => {
    const response = deferred<Finding>(); vi.mocked(api.updateFinding).mockReturnValue(response.promise);
    await openFinding(); await act(async () => {
      submit(); document.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.common.close}"]`)!.click();
    }); await flush();
    expect(document.querySelector('[role="dialog"]')).not.toBeNull();
    await act(async () => response.resolve(updated)); await flush();
  });
  it.each(["ru", "kk"] as const)("refreshes detail and counts after an uncertain PATCH in %s", async (locale) => {
    await openFinding();
    vi.mocked(api.updateFinding).mockRejectedValue(new Error("Synthetic response lost"));
    vi.mocked(api.finding).mockClear().mockResolvedValue(updated);
    await act(async () => submit()); await flush(); await show(createElement(FindingCard, { finding }), locale);
    expect(api.finding).toHaveBeenCalledExactlyOnceWith("f");
    expect(client.getQueryData(["findings", "p"])).toBeDefined();
    expect(client.getQueryState(["findings", "p"])?.isInvalidated).toBe(true);
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(dictionaries[locale].validation.statuses.confirmed);
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain("v2");
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(apiErrorCopy(undefined, locale));
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(dictionaries[locale].validation.decisionUncertain);
    expect(button(dictionaries[locale].validation.save).disabled).toBe(true);
    await act(async () => submit()); await flush();
    captureDialog("uncertain", locale);
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
  });
  it("stores a confirmed PATCH receipt before closing so a reopen cannot use the old version", async () => {
    await openFinding(); await act(async () => submit()); await flush();
    expect(client.getQueryData(["finding", "f"])).toEqual(updated);
    expect(document.querySelector('[role="dialog"]')).toBeNull();
  });
  it("refreshes a 409 and sends the displayed new version only on an explicit retry", async () => {
    await openFinding();
    vi.mocked(api.updateFinding).mockRejectedValueOnce(new ApiError(409, { status: 409, title: "Synthetic conflict" }));
    vi.mocked(api.finding).mockResolvedValue({ ...finding, version: 3 });
    await act(async () => submit()); await flush();
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain("v3");
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(dictionaries.ru.validation.conflict);
    expect(button(dictionaries.ru.validation.save).disabled).toBe(true);
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
    await act(async () => button(dictionaries.ru.validation.newDecision).click());
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenLastCalledWith("f", { status: "confirmed", expected_version: 3, comment: null });
  });
  it("never retries a finding PATCH from global mutation defaults", async () => {
    client.setDefaultOptions({ queries: { retry: false, staleTime: Infinity }, mutations: { retry: 1, retryDelay: 0 } });
    vi.mocked(api.updateFinding).mockRejectedValue(new Error("Synthetic response lost"));
    await openFinding(); await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("retains a pending decision across a locale switch to %s", async (locale) => {
    const response = deferred<Finding>(); vi.mocked(api.updateFinding).mockReturnValue(response.promise);
    await openFinding(); await act(async () => submit()); await flush();
    await show(createElement(FindingCard, { finding }), locale);
    expect(button(dictionaries[locale].validation.saving).disabled).toBe(true);
    expect(document.querySelector('textarea')?.disabled).toBe(true);
    captureDialog("saving", locale);
    await act(async () => response.resolve(updated)); await flush();
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
  });
  it("keeps a confirmed decision successful when refreshing the list fails", async () => {
    vi.spyOn(client, "invalidateQueries").mockRejectedValue(new Error("Synthetic read failure"));
    await openFinding(); await act(async () => submit()); await flush();
    expect(client.getQueryData(["finding", "f"])).toEqual(updated);
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
  });
  it("does not let a pre-PATCH detail read overwrite the confirmed receipt", async () => {
    await openFinding();
    const oldRead = deferred<Finding>(); vi.mocked(api.finding).mockReturnValue(oldRead.promise);
    // Simulate a background detail refresh begun after the displayed snapshot was read.
    vi.mocked(api.updateFinding).mockImplementationOnce(async () => {
      void client.refetchQueries({ queryKey: ["finding", "f"] });
      return updated;
    });
    await act(async () => submit()); await flush();
    expect(api.updateFinding).toHaveBeenCalledTimes(1);
    await act(async () => oldRead.resolve(finding)); await flush();
    expect(client.getQueryData(["finding", "f"])).toEqual(updated);
  });
  it("refreshes the original project after navigation without closing a different dialog", async () => {
    const response = deferred<Finding>(); vi.mocked(api.updateFinding).mockReturnValueOnce(response.promise);
    const invalidations = vi.spyOn(client, "invalidateQueries");
    await openFinding(); await act(async () => submit()); await flush();
    await show(null); await openFinding();
    await act(async () => response.resolve(updated)); await flush();
    expect(document.querySelector('[role="dialog"]')).not.toBeNull();
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["findings", "p"] });
  });
  it("does not label a definite 422 rejection as an uncertain save", async () => {
    vi.mocked(api.updateFinding).mockRejectedValue(new ApiError(422, { status: 422, title: "Synthetic invalid decision" }));
    await openFinding(); await act(async () => submit()); await flush();
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(apiErrorCopy({ status: 422, title: "Synthetic invalid decision" }, "ru"));
    expect(document.querySelector('[role="dialog"]')?.textContent).not.toContain(dictionaries.ru.validation.decisionUncertain);
  });
});
