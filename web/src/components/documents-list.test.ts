// @vitest-environment jsdom
import { apiErrorCopy } from "@/lib/api-error-copy";
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { api } from "@/lib/api/client";
import type { DocumentRecord, Job } from "@/lib/api/types";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { DocumentsList } from "./documents-list";
import { JobProgress } from "./job-progress";

const record = (i: number, status: Job["status"] = "COMPLETED"): DocumentRecord => ({
  id: `doc-${i}`, project_id: "project", filename_original: `Synthetic-${i}.pdf`,
  doc_type: "contract", language: "ru", sha256: "synthetic", size_bytes: 100,
  page_count: 1, status, created_at: "2026-11-04T00:00:00Z", index_status: "indexed",
  latest_job: { id: `job-${i}`, kind: "process", status, finished_at: null },
});
let root: Root, host: HTMLDivElement, client: QueryClient;
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(function (this: HTMLElement) { return this.classList.contains("documents-virtual-scroll") ? 560 : this.tagName === "TR" ? 104 : 0; });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1000);
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (this: HTMLElement) { return this.tagName === "TR" ? 104 : 560; });
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });
async function show(locale: Locale = "ru", projectId = "project") {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(DocumentsList, { projectId })))));
}
async function tick(ms = 20) { await act(async () => { await new Promise((r) => setTimeout(r, ms)); }); }
async function evidence(mode: string) {
  if (process.env.WEB_STATUS_EVIDENCE !== "true") return;
  const directory = ".smoke/documents-table";
  await mkdir(directory, { recursive: true });
  const css = await readFile("src/app/globals.css", "utf8");
  for (const locale of ["ru", "kk"] as const) {
    await show(locale);
    for (const theme of ["light", "dark"]) await writeFile(`${directory}/${mode}-${locale}-${theme}.html`, `<!doctype html><html lang="${locale}" data-theme="${theme}"><head><meta charset="utf-8"><title>Synthetic DOM evidence only</title><style>${css}</style></head><body><main>${host.innerHTML}</main></body></html>`);
  }
  await show("ru");
}

describe("project documents aggregate", () => {
  it("renders the project snapshot with zero job/history requests, including explicit no-job", async () => {
    const docs = [record(0), { ...record(1), latest_job: null }, record(2, "PROCESSING")];
    vi.spyOn(api, "documents").mockResolvedValue(docs);
    const histories = vi.spyOn(api, "jobs").mockResolvedValue([]);
    const jobs = vi.spyOn(api, "job");
    await show(); await tick();
    expect(api.documents).toHaveBeenCalledExactlyOnceWith("project");
    expect(histories).not.toHaveBeenCalled(); expect(jobs).not.toHaveBeenCalled();
    expect(host.querySelectorAll('tbody tr[data-document]')).toHaveLength(3);
    expect(host.textContent).toContain(dictionaries.ru.projects.noJobs);
    expect([...host.querySelectorAll("li")].find((row) => row.textContent?.includes(dictionaries.ru.jobs.PROCESSING))?.querySelector("strong")?.textContent).toBe("1");
  });
  it("polls one project while any job or index is live and stops after both finish", async () => {
    vi.useFakeTimers();
    const documents = vi.spyOn(api, "documents").mockResolvedValue([record(0, "PENDING"), record(1, "RETRYING")]);
    const histories = vi.spyOn(api, "jobs").mockResolvedValue([]); const jobs = vi.spyOn(api, "job");
    await show(); await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(documents).toHaveBeenCalledTimes(1);
    documents.mockResolvedValue([{ ...record(0), index_status: "pending" }, record(1)]);
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    expect(documents).toHaveBeenCalledTimes(2);
    documents.mockResolvedValue([record(0), record(1)]);
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    expect(documents).toHaveBeenCalledTimes(3);
    await act(async () => { await vi.advanceTimersByTimeAsync(20000); });
    expect(documents).toHaveBeenCalledTimes(3);
    expect(histories).not.toHaveBeenCalled(); expect(jobs).not.toHaveBeenCalled();
    expect(host.textContent).not.toContain(dictionaries.ru.jobs.RETRYING);
  });
  it("falls back only for rows omitting latest_job, sharing history with the summary", async () => {
    const legacy = record(2); delete legacy.latest_job;
    vi.spyOn(api, "documents").mockResolvedValue([record(0), { ...record(1), latest_job: null }, legacy]);
    vi.spyOn(api, "jobs").mockResolvedValue([]); const job = vi.spyOn(api, "job");
    await show(); await tick();
    expect(api.jobs).toHaveBeenCalledExactlyOnceWith(legacy.id);
    expect(job).not.toHaveBeenCalled();
  });
  it.each(["ru", "kk"] as const)("labels all index states and unknown enums in %s", async (locale) => {
    vi.spyOn(api, "documents").mockResolvedValue(["pending", "indexed", "not_indexed", "failed", "future_index"].map((index_status, i) => ({ ...record(i), index_status, language: "unknown", doc_type: "unknown" })));
    await show(locale); await tick();
    const t = dictionaries[locale];
    for (const label of [t.ui.indexPending, t.ui.indexed, t.ui.notIndexed, t.ui.indexFailed, t.ui.indexUnknown, t.ui.unknownDocType, t.ui.unknownLanguage]) expect(host.textContent).toContain(label);
    expect(host.querySelectorAll('.document-index[role="group"]')).toHaveLength(5);
    expect(host.textContent).not.toMatch(/future_index|unknown/);
  });
  it("virtualizes more than 100 rows and keeps every row reachable in page mode", async () => {
    vi.spyOn(api, "documents").mockResolvedValue(Array.from({ length: 205 }, (_, i) => record(i)));
    vi.spyOn(api, "jobs").mockResolvedValue([]);
    await show(); await tick();
    expect(host.querySelectorAll('tbody tr[data-document]').length).toBeGreaterThan(0);
    expect(host.querySelectorAll('tbody tr[data-document]').length).toBeLessThan(30);
    expect(host.querySelector('table')?.getAttribute("aria-rowcount")).toBe("206");
    await evidence("virtual");
    const viewport = host.querySelector<HTMLDivElement>(".documents-virtual-scroll")!;
    await act(async () => { viewport.scrollTop = 204 * 104; viewport.dispatchEvent(new Event("scroll")); });
    await tick();
    expect(host.textContent).toContain("Synthetic-204.pdf");
    expect(host.querySelectorAll('tbody tr[data-document]').length).toBeLessThan(30);
    const toggle = [...host.querySelectorAll("button")].find((b) => b.textContent === dictionaries.ru.ui.pageMode)!;
    await act(async () => toggle.click());
    expect(host.querySelectorAll('tbody tr[data-document]')).toHaveLength(50);
    await evidence("pages");
    for (let page = 0; page < 4; page++) {
      await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent === dictionaries.ru.ui.nextPage)!.click());
    }
    expect(host.querySelectorAll('tbody tr[data-document]')).toHaveLength(5);
    expect(host.textContent).toContain("Synthetic-204.pdf");
    expect([...host.querySelectorAll("button")].find((b) => b.textContent === dictionaries.ru.ui.nextPage)?.disabled).toBe(true);
    expect(api.jobs).not.toHaveBeenCalled();
    await show("kk"); expect(host.textContent).toContain("Synthetic-204.pdf");
    await show("kk", "other-project"); await tick();
    expect(host.textContent).toContain("Synthetic-0.pdf");
  }, 20_000);
  it("does not virtualize 100 rows", async () => {
    vi.spyOn(api, "documents").mockResolvedValue(Array.from({ length: 100 }, (_, i) => record(i)));
    await show(); await tick();
    expect(host.querySelectorAll('tbody tr[data-document]')).toHaveLength(100);
    expect(host.textContent).not.toContain(dictionaries.ru.ui.pageMode);
  });

  it("shares the list snapshot with the receipt and fetches job details once per status", async () => {
    vi.useFakeTimers();
    const document = record(0, "PROCESSING");
    client.setQueryData(["documents", "project"], [document]);
    const job = { ...document.latest_job, document_id: document.id, cancel_requested: false } as Job;
    vi.spyOn(api, "documents").mockResolvedValue([document]);
    const jobs = vi.spyOn(api, "job").mockResolvedValue(job);
    await act(async () => root.render(createElement(QueryClientProvider, { client }, createElement("div", null, createElement(DocumentsList, { projectId: "project" }), createElement(JobProgress, { initial: job, projectId: "project" })))));
    await act(async () => { await vi.advanceTimersByTimeAsync(6100); });
    expect(api.documents).toHaveBeenCalledTimes(3);
    expect(jobs).toHaveBeenCalledExactlyOnceWith(job.id);
    vi.mocked(api.documents).mockResolvedValue([record(0, "CANCELLED")]);
    await act(async () => client.setQueryData(["documents", "project"], [record(0, "CANCELLED")]));
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });
    expect(jobs).toHaveBeenCalledTimes(2);
    expect(host.textContent).not.toContain(dictionaries.ru.jobs.PROCESSING);
    expect(host.textContent).toContain(dictionaries.ru.jobs.CANCELLED);
  });

  it("retains rows with a visible retry when a live project poll fails", async () => {
    vi.useFakeTimers();
    const documents = vi.spyOn(api, "documents").mockResolvedValue([record(0, "QUEUED")]);
    await show(); await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    documents.mockRejectedValue(new Error("synthetic-offline"));
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    expect(host.textContent).toContain("Synthetic-0.pdf");
    expect(host.textContent).toContain(apiErrorCopy(undefined, "ru"));
    const retry = [...host.querySelectorAll("button")].find((button) => button.textContent === dictionaries.ru.common.retry)!;
    documents.mockResolvedValue([record(0)]);
    await act(async () => { retry.click(); await vi.advanceTimersByTimeAsync(20); });
    expect(host.textContent).not.toContain(apiErrorCopy(undefined, "ru"));
    expect(host.textContent).toContain(dictionaries.ru.jobs.COMPLETED);
  });

  it("fetches complete controls on demand and refreshes the project after a cancellation", async () => {
    const document = record(0, "QUEUED");
    vi.spyOn(api, "documents").mockResolvedValue([document]);
    const job = { ...document.latest_job, document_id: document.id, cancel_requested: false } as Job;
    const details = vi.spyOn(api, "job").mockResolvedValue(job);
    vi.spyOn(api, "cancelJob").mockImplementation(async () => {
      const cancelled = { ...job, status: "CANCELLED" as const, cancel_requested: true };
      details.mockResolvedValue(cancelled);
      vi.mocked(api.documents).mockResolvedValue([record(0, "CANCELLED")]);
      return cancelled;
    });
    await show(); await tick(); expect(details).not.toHaveBeenCalled();
    const trigger = [...host.querySelectorAll("button")].find((button) => button.textContent === dictionaries.ru.ui.jobDetails)!;
    expect(host.querySelector(`[id="${trigger.getAttribute("aria-describedby")}"]`)?.textContent).toBe(document.filename_original);
    await act(async () => trigger.click());
    await tick(); expect(details).toHaveBeenCalledExactlyOnceWith("job-0");
    expect(globalThis.document.activeElement).toBe(host.querySelector(".document-job-details"));
    await act(async () => {
      const cancel = [...host.querySelectorAll("button")].find((button) => button.textContent === dictionaries.ru.jobs.cancel)!;
      cancel.click(); cancel.click();
    });
    await tick();
    expect(api.cancelJob).toHaveBeenCalledExactlyOnceWith("job-0");
    expect(host.textContent).toContain(dictionaries.ru.jobs.CANCELLED);
    expect(host.textContent).not.toContain(dictionaries.ru.jobs.QUEUED);
    await act(async () => [...host.querySelectorAll("button")].find((button) => button.textContent === dictionaries.ru.common.close)!.click());
    expect(globalThis.document.activeElement).toBe(trigger);
  });
});
