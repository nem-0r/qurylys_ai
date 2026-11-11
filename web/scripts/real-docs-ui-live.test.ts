// @vitest-environment jsdom
/** Opt-in GET-only local corpus UI check; never prints source text or changes data. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnalyzerDocument } from "../src/components/analyzer-page";
import { ReviewDecisionForm } from "../src/components/review-session";
import type { PendingReview } from "../src/lib/api/review-types";
import { FieldCard } from "../src/components/field-card";
import { api, ApiError } from "../src/lib/api/client";
import { BoqLines, BoqLineCard } from "../src/components/boq-lines";
import { FindingSummary, FindingCard } from "../src/components/finding-card";
import { ValidationPage } from "../src/components/validation-page";
import { LocalePreview } from "../src/components/i18n-provider";
import { dictionaries } from "../src/lib/locale-store";
import { formatNumber } from "../src/lib/number-format";
import type { BoqLinesResponse, FindingsPage } from "../src/lib/api/types";
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: () => null }));
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "/local-source.pdf" }, retry: () => {} }) }));
vi.mock("../src/components/providers", () => ({ useWorkspace: () => ({ projectId: "unused" }) }));
const state = JSON.parse(readFileSync("../var/real_docs/API_STATE.reprocess4.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const nativeFetch = globalThis.fetch;
async function get(path: string) {
  const response = await nativeFetch(`${base}/api/v1${path}`);
  expect(response.status === 200).toBe(true);
  return response.json();
}
const first: FindingsPage = await get(`/projects/${state.project_id}/findings?limit=50`);
const boq: BoqLinesResponse = await get(`/documents/${state.documents.Reba2ef9e86a3fbc3.document_id}/boq-lines`);
const laterBoq: BoqLinesResponse = await get(`/documents/${state.documents.Raf16efff9ba6f38d.document_id}/boq-lines`);
console.info(JSON.stringify({ findings: first.counts.total, run: first.run?.id, sampledBoqRows: boq.lines.length }));
it.each(["ru", "kk"] as const)("uses a localized schema fallback on an actual row with synthetic future metadata in %s", (locale) => {
  const t = dictionaries[locale];
  const actual = boq.lines[0];
  expect(!!actual).toBe(true);
  const draw = (parse_flags: string[]) => new DOMParser().parseFromString(renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(BoqLineCard, {
    line: { ...actual, parse_flags }, onSource: () => {},
  }))), "text/html");
  const original = draw(actual.parse_flags);
  const unknown = draw([...actual.parse_flags.filter((flag) => !flag.startsWith("table_schema:") && !flag.startsWith("column_confidence:")), "table_schema:future_schema", "column_confidence:0.46"]);
  expect(unknown.querySelector(".boq-schema")?.textContent === `${t.boq.schemaLine}: ${t.ui.unknownType} · ${t.boq.columnConfidence} 46%`).toBe(true);
  expect(!unknown.body.textContent?.includes("future_schema")).toBe(true);
  expect([...unknown.querySelectorAll(".boq-values dd")].map((node) => node.textContent).join("|") === [...original.querySelectorAll(".boq-values dd")].map((node) => node.textContent).join("|")).toBe(true);
  expect(unknown.querySelectorAll(".boq-sources button").length === original.querySelectorAll(".boq-sources button").length).toBe(true);
});
it.each(["ru", "kk"] as const)("retains an actual later findings page after an injected refresh failure in %s", async (locale) => {
  expect(!!first.next_cursor).toBe(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["findings", state.project_id, "list"], first);
  const readPage = async (_id: string, options?: Parameters<typeof api.findingsPage>[1]) => get(`/projects/${state.project_id}/findings?${new URLSearchParams({ limit: "50", ...(options?.cursor ? { cursor: options.cursor } : {}), ...(options?.run_id ? { run_id: options.run_id } : {}) })}`);
  const read = vi.spyOn(api, "findingsPage").mockImplementation(readPage);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const t = dictionaries[locale];
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); }); };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ValidationPage, { projectId: state.project_id })))));
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === t.ui.nextPage)!.click());
    for (let i = 0; i < 100 && !host.querySelector(".finding"); i++) await flush();
    expect(host.textContent?.includes(`51–100 / ${formatNumber(first.counts.total)}`)).toBe(true);
    const card = host.querySelector(".finding")!;
    const review = card.querySelector<HTMLButtonElement>("button")!;
    review.focus();
    read.mockRejectedValue(new Error("Synthetic later page refresh failure"));
    await act(async () => client.refetchQueries({ queryKey: ["findings", state.project_id, "page"] })); await flush();
    expect(host.querySelector(".finding") === card).toBe(true);
    expect(document.activeElement === review).toBe(true);
    expect(host.textContent?.includes(t.validation.resultsRefreshUncertain)).toBe(true);
    read.mockImplementation(readPage);
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === t.common.retry)!.click());
    for (let i = 0; i < 100 && host.textContent?.includes(t.validation.resultsRefreshUncertain); i++) await flush();
    expect(host.querySelector(".finding") === card).toBe(true);
    expect(!host.textContent?.includes(t.validation.resultsRefreshUncertain)).toBe(true);
    expect(document.activeElement === host.querySelector('[role="region"]')).toBe(true);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); read.mockRestore(); vi.unstubAllGlobals(); }
});
it.each(["ru", "kk"] as const)("retains real validation filters after an injected list read failure in %s", async (locale) => {
  const key = ["findings", state.project_id, "list"];
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(key, first);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const read = vi.spyOn(api, "findingsPage").mockRejectedValue(new Error("Synthetic list read failure"));
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const t = dictionaries[locale];
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); }); };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ValidationPage, { projectId: state.project_id })))));
    const category = host.querySelector<HTMLSelectElement>('[name="finding_category"]')!;
    category.focus();
    await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); }); await flush();
    expect(host.querySelector('[name="finding_category"]') === category).toBe(true);
    expect(document.activeElement === category).toBe(true);
    expect(host.textContent?.includes(t.validation.resultsRefreshUncertain)).toBe(true);
    read.mockImplementation(async () => get(`/projects/${state.project_id}/findings?limit=50`));
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === t.common.retry)!.click());
    for (let i = 0; i < 100 && host.textContent?.includes(t.validation.resultsRefreshUncertain); i++) await flush();
    expect(!host.textContent?.includes(t.validation.resultsRefreshUncertain)).toBe(true);
    expect(host.querySelector('[name="finding_category"]') === category).toBe(true);
    expect(document.activeElement?.getAttribute("aria-label") === t.validation.title).toBe(true);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
it.each(["ru", "kk"] as const)("retains actual BoQ page and focus after an injected read failure in %s", async (locale) => {
  const id = state.documents.Reba2ef9e86a3fbc3.document_id;
  const doc = await get(`/documents/${id}`);
  const jobs = await get(`/documents/${id}/jobs`);
  const fields = (await get(`/documents/${id}/fields`)).fields;
  const pages = await get(`/documents/${id}/pages`);
  const job = jobs[0];
  const key = ["boq-lines", id, job.id, job.status];
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["document", id], doc);
  client.setQueryData(["jobs", id], jobs);
  client.setQueryData(["job", job.id], job);
  client.setQueryData(["pages", id, job.id, job.status], pages);
  client.setQueryData(["fields", id, job.id, job.status], fields);
  client.setQueryData(key, boq);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const read = vi.spyOn(api, "boqLines").mockRejectedValue(new Error("Synthetic read failure"));
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const t = dictionaries[locale];
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); }); };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id, fieldId: null, source: {} })))));
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === t.ui.nextPage)!.click());
    const row = host.querySelector(".boq-line");
    const input = host.querySelector<HTMLInputElement>('[name="boq-result-page"]')!;
    expect(input.value === "2").toBe(true); input.focus();
    await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); }); await flush();
    expect(host.querySelector(".boq-line") === row).toBe(true);
    expect(document.activeElement === input).toBe(true);
    expect(host.textContent?.includes(t.analyzer.boqRefreshUncertain)).toBe(true);
    read.mockImplementation(async () => get(`/documents/${id}/boq-lines`));
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === t.common.retry)!.click());
    for (let i = 0; i < 100 && host.textContent?.includes(t.analyzer.boqRefreshUncertain); i++) await flush();
    expect(!host.textContent?.includes(t.analyzer.boqRefreshUncertain)).toBe(true);
    expect(host.querySelector(".boq-line") === row).toBe(true);
    expect(host.querySelector<HTMLInputElement>('[name="boq-result-page"]')?.value === "2").toBe(true);
    expect(document.activeElement === host.querySelector(".fields-panel")).toBe(true);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); read.mockRestore(); vi.unstubAllGlobals(); }
});
it.each(["ru", "kk"] as const)("matches actual finding row numbers within its recorded extraction generation in %s", async (locale) => {
  const page: FindingsPage = await get(`/projects/${state.project_id}/findings?limit=50&category=arithmetic_mismatch&run_id=${first.run!.id}`);
  const finding = page.items.find((item) => item.document_id && item.affected_lines.length === 1 && item.affected_boq_line_ids.length === 1)!;
  expect(!!finding).toBe(true);
  // Findings retain immutable old line IDs after re-extraction. Compare the
  // recorded input generation, never silently substitute current analyzer rows.
  const manifest = page.run?.counts?.input_manifest as { documents?: [string, string, string][] } | undefined;
  const sourceRun = manifest?.documents?.find(([id]) => id === finding.document_id)?.[2];
  expect(typeof sourceRun === "string" && sourceRun.length > 0).toBe(true);
  const lines: BoqLinesResponse = await get(`/documents/${finding.document_id}/boq-lines?run_id=${encodeURIComponent(sourceRun!)}`);
  expect(lines.extraction_run_id).toBe(sourceRun);
  const line = lines.lines.find((item) => item.id === finding.affected_boq_line_ids[0])!;
  expect(!!line && line.row_index === finding.affected_lines[0]).toBe(true);
  const render = (component: React.ReactNode) => new DOMParser().parseFromString(renderToStaticMarkup(createElement(LocalePreview, { locale }, component)), "text/html");
  const summary = render(createElement(FindingSummary, { finding }));
  const row = [...summary.querySelectorAll("dt")].find((dt) => dt.textContent === dictionaries[locale].validation.lines)!.nextElementSibling;
  expect(row?.textContent === formatNumber(line.row_index + 1)).toBe(true);
  const card = render(createElement(BoqLineCard, { line, onSource: () => {} }));
  expect(card.querySelector("h3")?.textContent?.startsWith(`${dictionaries[locale].boq.row} ${formatNumber(line.row_index + 1)} ·`)).toBe(true);
});
it.each(["ru", "kk"] as const)("formats an actual later BoQ row consistently in %s", (locale) => {
  const line = laterBoq.lines.find((item) => item.row_index >= 1000)!;
  expect(!!line).toBe(true);
  const t = dictionaries[locale];
  const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(BoqLineCard, { line, onSource: () => {} })));
  const doc = new DOMParser().parseFromString(html, "text/html");
  const row = formatNumber(line.row_index + 1);
  expect(row.includes("\u00a0")).toBe(true);
  expect(doc.querySelector("h3")?.textContent?.startsWith(`${t.boq.row} ${row} ·`)).toBe(true);
  expect(doc.querySelector(".boq-sources")?.getAttribute("aria-label")).toBe(`${t.analyzer.source} · ${t.boq.row} ${row}`);
  const buttons = doc.querySelectorAll(".boq-sources button");
  expect(buttons.length > 0).toBe(true);
  for (const button of buttons) expect(button.getAttribute("aria-label")?.includes(`${t.boq.row.toLowerCase()} ${row},`)).toBe(true);
});
it.each(["ru", "kk"] as const)("renders real large BoQ metadata in %s", (locale) => {
  const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(BoqLines, { data: boq, onSource: () => {} })));
  const doc = new DOMParser().parseFromString(html, "text/html");
  const cards = doc.querySelectorAll(".boq-line");
  expect(cards.length === Math.min(100, boq.lines.length)).toBe(true);
  expect(doc.querySelectorAll(".boq-schema").length < cards.length).toBe(true);
  const summaries = boq.lines.slice(0, 100).filter((line) => ["section", "subtotal", "total", "vat", "total_with_vat"].includes(line.row_kind));
  expect(doc.querySelectorAll(".boq-summary-row").length === summaries.length).toBe(true);
  expect(html.includes("column_confidence:")).toBe(false);
  expect(html.includes("cost_component")).toBe(false);
});
it.each(["ru", "kk"] as const)("paginates actual current findings and resolves a direct link in %s", async (locale) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const paths: string[] = [];
  let releaseCursor!: () => void;
  // Delay only delivery; the response still comes from a real GET-only snapshot.
  const cursorGate = new Promise<void>((resolve) => { releaseCursor = resolve; });
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    expect(!init?.method || init.method === "GET").toBe(true);
    const path = String(input);
    expect(path.startsWith("/api/v1/")).toBe(true);
    paths.push(path);
    const response = await nativeFetch(`${base}${path}`, init);
    if (new URL(path, base).searchParams.has("cursor")) await cursorGate;
    return response;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const show = async (findingId?: string) => {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ValidationPage, { projectId: state.project_id, findingId })))));
  };
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await show(); await settle(() => host.querySelectorAll(".finding").length === 50);
    expect(host.textContent?.includes(formatNumber(first.counts.total))).toBe(true);
    expect(host.textContent?.includes(`1–50 / ${formatNumber(first.counts.total)}`)).toBe(true);
    const next = [...host.querySelectorAll("button")].find((b) => b.textContent === dictionaries[locale].ui.nextPage)!;
    next.focus();
    await act(async () => next.click());
    const category = host.querySelector<HTMLSelectElement>('select[name="finding_category"]')!;
    category.focus();
    releaseCursor();
    await settle(() => !!host.textContent?.includes("51–100"));
    expect(document.activeElement === category).toBe(true);
    expect(paths.some((path) => path.includes("run_id=") && path.includes("cursor="))).toBe(true);
    const id = first.items[0].id;
    await show(id); await settle(() => host.querySelectorAll(".finding").length === 1);
    expect(paths.includes(`/api/v1/findings/${id}`)).toBe(true);
    expect(host.querySelectorAll("a[href*='/analyzer?']").length > 0 || first.items[0].evidence.length === 0).toBe(true);
    expect(paths.every((path) => !path.includes("/validate"))).toBe(true);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("filters real findings across the whole snapshot in %s", async (locale) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const paths: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    expect(!init?.method || init.method === "GET").toBe(true);
    const path = String(input); expect(path.startsWith("/api/v1/")).toBe(true);
    paths.push(path); return nativeFetch(`${base}${path}`, init);
  });
  const severity = first.counts.by_severity.error > 50 ? "error" : Object.entries(first.counts.by_severity).sort((a, b) => b[1] - a[1])[0][0];
  const params = new URLSearchParams({ limit: "50", run_id: first.run!.id, severity });
  const expected: FindingsPage = await get(`/projects/${state.project_id}/findings?${params}`);
  expect(expected.items.every((f) => f.severity === severity)).toBe(true);
  expect(expected.counts.total === first.counts.total).toBe(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ValidationPage, { projectId: state.project_id })))));
    await settle(() => host.querySelectorAll(".finding").length === 50);
    const select = host.querySelector<HTMLSelectElement>('select[name="finding_severity"]')!;
    await act(async () => { select.value = severity; select.dispatchEvent(new Event("change", { bubbles: true })); });
    await settle(() => !!host.textContent?.includes(dictionaries[locale].validation.filterHelp));
    expect(host.querySelectorAll(".finding").length === expected.items.length).toBe(true);
    expect(paths.some((path) => { const p = new URL(path, base).searchParams; return p.get("severity") === severity && p.get("run_id") === first.run!.id && !p.has("cursor"); })).toBe(true);
    expect(host.textContent?.includes(` / ${formatNumber(first.counts.total)}`)).toBe(false);
    if (expected.next_cursor) {
      const next = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].ui.nextPage)!;
      await act(async () => next.click());
      await settle(() => !!host.textContent?.includes("51–"));
      expect(paths.some((path) => { const p = new URL(path, base).searchParams; return p.get("severity") === severity && p.get("run_id") === first.run!.id && p.get("cursor") === expected.next_cursor; })).toBe(true);
    }
    const reset = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].validation.filterReset)!;
    reset.focus();
    expect(document.activeElement === reset).toBe(true);
    await act(async () => reset.click());
    await settle(() => !!host.textContent?.includes(`1–50 / ${formatNumber(first.counts.total)}`));
    expect(document.activeElement === host.querySelector('select[name="finding_category"]')).toBe(true);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals(); }
});


it.each(["ru", "kk"] as const)("distinguishes a stale source link on the actual extraction snapshot in %s", async (locale) => {
  const id = state.documents.Reba2ef9e86a3fbc3.document_id;
  const document = await get(`/documents/${id}`);
  const jobs = await get(`/documents/${id}/jobs`);
  const fields = (await get(`/documents/${id}/fields`)).fields;
  const pages = await get(`/documents/${id}/pages`);
  const job = jobs[0];
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  try {
    client.setQueryData(["document", id], document);
    client.setQueryData(["jobs", id], jobs);
    client.setQueryData(["job", job.id], job);
    client.setQueryData(["pages", id, job.id, job.status], pages);
    client.setQueryData(["fields", id, job.id, job.status], fields);
    client.setQueryData(["boq-lines", id, job.id, job.status], boq);
    const render = (lineId: string, fieldId: string | null = null) => renderToStaticMarkup(createElement(LocalePreview, { locale },
      createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id, fieldId, lineId, source: { page: 1 } }))));
    const stale = render("synthetic-absent-line", "synthetic-absent-field");
    expect(stale.includes(dictionaries[locale].analyzer.linkedLineMissing)).toBe(true);
    expect(stale.includes(dictionaries[locale].analyzer.linkedFieldMissing)).toBe(true);
    expect(render(boq.lines[boq.lines.length - 1].id).includes(dictionaries[locale].analyzer.linkedLineMissing)).toBe(false);
  } finally { client.clear(); }
});


it.each(["ru", "kk"] as const)("reconciles a simulated lost decision response with GET-only real field reads in %s", async (locale) => {
  const id = state.documents.R0001.document_id;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const paths: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    expect(!init?.method || init.method === "GET").toBe(true);
    const path = String(input); expect(path.startsWith("/api/v1/")).toBe(true);
    paths.push(path); return nativeFetch(`${base}${path}`, init);
  });
  // No review request reaches the API. Only the lost response is simulated.
  const review = vi.spyOn(api, "review").mockRejectedValue(new Error("Synthetic lost response"));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  function CurrentField() {
    const fields = useQuery({ queryKey: ["fields", id], queryFn: () => api.fields(id) });
    return fields.data?.[0] ? createElement(FieldCard, { field: fields.data[0], documentId: id, active: false, onSource: () => {} }) : null;
  }
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(CurrentField)))));
    await settle(() => !!host.querySelector(".field-card"));
    const reject = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].ui.reject)!;
    await act(async () => reject.click());
    await settle(() => paths.filter((path) => path === `/api/v1/documents/${id}/fields`).length === 2);
    await settle(() => !!host.textContent?.includes(locale === "ru" ? "Ответ на решение не получен" : "Шешімге жауап алынбады"));
    expect(review.mock.calls.length === 1).toBe(true);
    expect(paths.every((path) => path === `/api/v1/documents/${id}/fields`)).toBe(true);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); review.mockRestore(); vi.unstubAllGlobals(); }
});

it.each(["ru", "kk"] as const)("returns keyboard position after cancelling an actual corpus field editor in %s", async (locale) => {
  const id = state.documents.R0001.document_id;
  const fields = (await get(`/documents/${id}/fields`)).fields;
  expect(fields.length > 0).toBe(true);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const review = vi.spyOn(api, "review").mockRejectedValue(new Error("No live review allowed"));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client },
      createElement(FieldCard, { field: fields[0], documentId: id, active: false, onSource: () => {} })))));
    const opener = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].analyzer.edit)!;
    opener.focus();
    await act(async () => opener.click());
    expect(document.querySelector('[role="dialog"]') !== null).toBe(true);
    const cancel = [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent === dictionaries[locale].common.cancel)!;
    await act(async () => cancel.click());
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
    expect(document.querySelector('[role="dialog"]') === null).toBe(true);
    expect(document.activeElement === opener).toBe(true);
    expect(review.mock.calls.length === 0).toBe(true);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); review.mockRestore(); vi.unstubAllGlobals(); }
});


it.each(["ru", "kk"] as const)("keeps a real finding draft through failed and unchanged GET refresh in %s", async (locale) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let failRead = false;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    expect(!init?.method || init.method === "GET").toBe(true);
    const path = String(input);
    expect(path.startsWith("/api/v1/")).toBe(true);
    if (failRead) throw new Error("Injected local delivery failure");
    return nativeFetch(`${base}${path}`, init);
  });
  const finding = first.items[0];
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(FindingCard, { finding })))));
    const open = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].validation.review)!;
    await act(async () => open.click());
    await settle(() => !!document.querySelector('textarea[name="finding_comment"]'));
    const comment = document.querySelector<HTMLTextAreaElement>('textarea[name="finding_comment"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(comment, "Synthetic unsent UI draft");
      comment.dispatchEvent(new Event("input", { bubbles: true }));
    });
    comment.focus();
    failRead = true;
    await act(async () => client.refetchQueries({ queryKey: ["finding", finding.id], exact: true }));
    await settle(() => !!document.querySelector('[role="dialog"]')?.textContent?.includes(dictionaries[locale].validation.refreshUncertain));
    expect(document.querySelector('textarea[name="finding_comment"]') === comment).toBe(true);
    expect(document.activeElement === comment).toBe(true);
    const blocked = [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].validation.save)!;
    expect(blocked.disabled).toBe(true);
    failRead = false;
    await act(async () => client.refetchQueries({ queryKey: ["finding", finding.id], exact: true }));
    await settle(() => !client.isFetching());
    const detail = client.getQueryData<typeof finding>(["finding", finding.id])!;
    expect(detail.version === finding.version).toBe(true);
    expect(comment.value).toBe("Synthetic unsent UI draft");
    const save = [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].validation.save)!;
    await settle(() => !save.disabled);
    expect(document.querySelector('[role="dialog"]')?.textContent?.includes(dictionaries[locale].validation.draftChanged)).toBe(false);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals(); }
});

it.each(["ru", "kk"] as const)("retains an actual analyzer draft through failed field refresh and modal retry in %s", async (locale) => {
  const id = state.documents.R0001.document_id;
  const record = await get(`/documents/${id}`);
  const jobs = await get(`/documents/${id}/jobs`);
  const job = jobs[0];
  const fields = (await get(`/documents/${id}/fields`)).fields;
  const pages = await get(`/documents/${id}/pages`);
  const lines = await get(`/documents/${id}/boq-lines`);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    expect(!init?.method || init.method === "GET").toBe(true);
    const path = String(input); expect(path.startsWith("/api/v1/")).toBe(true);
    return nativeFetch(`${base}${path}`, init);
  });
  const review = vi.spyOn(api, "review").mockRejectedValue(new Error("Live writes forbidden"));
  const read = vi.spyOn(api, "fields");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["document", id], record);
  client.setQueryData(["jobs", id], jobs);
  client.setQueryData(["job", job.id], job);
  client.setQueryData(["pages", id, job.id, job.status], pages);
  const key = ["fields", id, job.id, job.status];
  client.setQueryData(key, fields);
  client.setQueryData(["boq-lines", id, job.id, job.status], lines);
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id, fieldId: null, source: {} })))));
    const opener = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].analyzer.edit)!;
    await act(async () => opener.click());
    const draft = document.querySelector<HTMLTextAreaElement>('textarea[name="comment"]')!;
    draft.value = "Synthetic draft"; draft.focus();
    read.mockRejectedValueOnce(new Error("Injected delivery failure"));
    await act(async () => { await client.invalidateQueries({ queryKey: key }); });
    await settle(() => !!document.querySelector('[role="dialog"]')?.textContent?.includes(dictionaries[locale].analyzer.fieldsRefreshUncertain));
    expect(document.querySelector('textarea[name="comment"]') === draft).toBe(true);
    expect(draft.value === "Synthetic draft" && document.activeElement === draft).toBe(true);
    const dialog = document.querySelector('[role="dialog"]')!;
    const save = [...dialog.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].common.save)!;
    expect(save.disabled).toBe(true);
    await act(async () => { dialog.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
    expect(review.mock.calls.length === 0).toBe(true);
    const retry = [...dialog.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].common.retry)!;
    retry.focus(); await act(async () => retry.click());
    await settle(() => !save.disabled);
    expect(document.querySelector('textarea[name="comment"]') === draft && draft.value === "Synthetic draft").toBe(true);
    expect(document.activeElement === dialog.querySelector("form")).toBe(true);
    expect(read.mock.calls.length === 2 && review.mock.calls.length === 0).toBe(true);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); read.mockRestore(); review.mockRestore(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("retains an actual analyzer draft through failed metadata refresh and retry in %s", async (locale) => {
  const id = state.documents.R0001.document_id;
  const record = await get(`/documents/${id}`);
  const jobs = await get(`/documents/${id}/jobs`);
  const job = jobs[0];
  const fields = (await get(`/documents/${id}/fields`)).fields;
  const pages = await get(`/documents/${id}/pages`);
  const lines = await get(`/documents/${id}/boq-lines`);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    expect(!init?.method || init.method === "GET").toBe(true);
    const path = String(input); expect(path.startsWith("/api/v1/")).toBe(true);
    return nativeFetch(`${base}${path}`, init);
  });
  const review = vi.spyOn(api, "review").mockRejectedValue(new Error("Live writes forbidden"));
  const read = vi.spyOn(api, "document");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["document", id], record);
  client.setQueryData(["jobs", id], jobs);
  client.setQueryData(["job", job.id], job);
  client.setQueryData(["pages", id, job.id, job.status], pages);
  const key = ["document", id];
  client.setQueryData(["fields", id, job.id, job.status], fields);
  client.setQueryData(["boq-lines", id, job.id, job.status], lines);
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id, fieldId: null, source: {} })))));
    const opener = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].analyzer.edit)!;
    await act(async () => opener.click());
    const draft = document.querySelector<HTMLTextAreaElement>('textarea[name="comment"]')!;
    draft.value = "Synthetic draft"; draft.focus();
    read.mockRejectedValueOnce(new Error("Injected delivery failure"));
    await act(async () => { await client.invalidateQueries({ queryKey: key }); });
    await settle(() => !!host.textContent?.includes(dictionaries[locale].analyzer.documentRefreshUncertain));
    expect(document.querySelector('textarea[name="comment"]') === draft).toBe(true);
    expect(draft.value === "Synthetic draft" && document.activeElement === draft).toBe(true);
    // Field decisions retain their separate authoritative GET/sequence fence.
    const dialog = document.querySelector('[role="dialog"]')!;
    const save = [...dialog.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].common.save)!;
    expect(save.disabled).toBe(false);
    await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); });
    await settle(() => !host.textContent?.includes(dictionaries[locale].analyzer.documentRefreshUncertain));
    expect(document.querySelector('textarea[name="comment"]') === draft && draft.value === "Synthetic draft").toBe(true);
    expect(document.activeElement === draft).toBe(true);
    expect(read.mock.calls.length === 2 && review.mock.calls.length === 0).toBe(true);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); read.mockRestore(); review.mockRestore(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("retains session correction input across failed reads of actual contract fields in %s", async (locale) => {
  const { ReviewDecisionForm } = await import("../src/components/review-session");
  const id = state.documents.R0001.document_id;
  const record = await get(`/documents/${id}`);
  const initial = (await get(`/documents/${id}/fields`)).fields;
  const field = initial.find((f: { value_type: string; current_value: string | null }) => f.value_type === "decimal" && f.current_value !== null)!;
  expect(!!field).toBe(true);
  // Synthetic checkpoint, actual immutable GET snapshot. Restrict the form's
  // project scan to this document so this UI diagnostic doesn't read 101 PDFs.
  const pending: import("../src/lib/api/review-types").PendingReview = {
    type: "finding_review", session_id: "synthetic-unsent", evidence: [], model_suggestion: null,
    finding: { id: "synthetic-unsent", subject_key: "synthetic", rule_id: "synthetic", category: "requires_review", severity: "warning", explanation: "Synthetic UI check", expected: null, actual: null, details: {}, affected_fields: [field.field_name], affected_lines: [], document_id: id, status: "open", version: 1, field_ids: [field.id], field_seqs: { [field.id]: field.review_seq } },
    allowed_decisions: ["correct"], suggested_action: { decision: "correct", source: "rule" }, progress: { decisions_made: 0, open_in_queue: 1 },
  };
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    expect(!init?.method || init.method === "GET").toBe(true);
    const path = String(input); expect(path.startsWith("/api/v1/")).toBe(true);
    return nativeFetch(`${base}${path}`, init);
  });
  const documents = vi.spyOn(api, "documents").mockResolvedValue([record]);
  const read = vi.spyOn(api, "fields");
  const submit = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const key = ["review-fields", state.project_id, "synthetic-unsent", 1];
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ReviewDecisionForm, { pending, projectId: state.project_id, busy: false, submit })))));
    await settle(() => !!host.querySelector('input[name="value"]'));
    const input = host.querySelector<HTMLInputElement>('input[name="value"]')!;
    input.value = "9007199254740993.03"; input.focus();
    read.mockRejectedValueOnce(new Error("Injected GET delivery failure"));
    await act(async () => { await client.invalidateQueries({ queryKey: key }); });
    await settle(() => !!host.textContent?.includes(dictionaries[locale].analyzer.fieldsRefreshUncertain));
    expect(host.querySelector('input[name="value"]') === input && input.value === "9007199254740993.03").toBe(true);
    expect(document.activeElement === input).toBe(true);
    await act(async () => { host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
    expect(submit.mock.calls.length === 0).toBe(true);
    const retry = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === dictionaries[locale].common.retry)!;
    retry.focus(); await act(async () => retry.click());
    const save = host.querySelector<HTMLButtonElement>('button[type="submit"]')!;
    await settle(() => !save.disabled);
    expect(host.querySelector('input[name="value"]') === input && input.value === "9007199254740993.03").toBe(true);
    expect(document.activeElement === host.querySelector("form")).toBe(true);
    expect(read.mock.calls.length === 3 && submit.mock.calls.length === 0).toBe(true);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); documents.mockRestore(); read.mockRestore(); vi.unstubAllGlobals();
  }
});


it.each(["ru", "kk"] as const)("hides actual cached analyzer results after an injected document endpoint denial in %s", async (locale) => {
  const id = state.documents.Reba2ef9e86a3fbc3.document_id;
  const record = await get(`/documents/${id}`);
  const jobs = await get(`/documents/${id}/jobs`);
  const job = jobs[0];
  const fields = (await get(`/documents/${id}/fields`)).fields;
  const pages = await get(`/documents/${id}/pages`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["document", id], record);
  client.setQueryData(["jobs", id], jobs);
  client.setQueryData(["job", job.id], job);
  client.setQueryData(["pages", id, job.id, job.status], pages);
  client.setQueryData(["fields", id, job.id, job.status], fields);
  const key = ["boq-lines", id, job.id, job.status];
  client.setQueryData(key, boq);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const read = vi.spyOn(api, "boqLines");
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); }); };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id, fieldId: null, source: {} })))));
    expect(host.querySelectorAll(".boq-line").length > 0).toBe(true);
    for (const status of [401, 403, 404]) {
      read.mockRejectedValue(new ApiError(status, { status, title: "Injected access failure" }));
      await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); }); await flush();
      expect(host.querySelector(".boq-line") === null).toBe(true);
      expect(host.querySelector(".analyzer-document-bar") === null).toBe(true);
      expect(host.querySelector('[role="alert"]') !== null).toBe(true);
      read.mockRejectedValue(new ApiError(503, { status: 503, title: "Injected outage after refusal" }));
      await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === dictionaries[locale].common.retry)!.click()); await flush();
      expect(host.querySelector(".boq-line") === null).toBe(true);
      expect(host.querySelector(".analyzer-document-bar") === null).toBe(true);
      read.mockImplementation(async () => get(`/documents/${id}/boq-lines`));
      await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === dictionaries[locale].common.retry)!.click()); await flush();
      for (let i = 0; i < 100 && !host.querySelector(".boq-line"); i++) await flush();
      expect(host.querySelectorAll(".boq-line").length > 0).toBe(true);
    }
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); read.mockRestore(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("hides cached real validation snapshots after injected definitive read failures in %s", async (locale) => {
  const key = ["findings", state.project_id, "list"];
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(key, first);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const readPage = async (_id: string, options?: Parameters<typeof api.findingsPage>[1]) => get(`/projects/${state.project_id}/findings?${new URLSearchParams({ limit: "50", ...(options?.cursor ? { cursor: options.cursor } : {}), ...(options?.run_id ? { run_id: options.run_id } : {}) })}`);
  const read = vi.spyOn(api, "findingsPage").mockImplementation(readPage);
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const t = dictionaries[locale];
  const click = async (label: string) => { await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === label)!.click()); };
  const settle = async (predicate: () => boolean) => {
    for (let i = 0; i < 100 && !predicate(); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(predicate()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ValidationPage, { projectId: state.project_id })))));
    for (const mode of ["list", "page"] as const) {
      if (mode === "page") { await click(t.ui.nextPage); await settle(() => !!host.textContent?.includes("51–100")); }
      for (const status of [401, 403, 404]) {
        read.mockRejectedValue(new ApiError(status, { status, title: "Injected access failure" }));
        await act(async () => client.refetchQueries({ queryKey: mode === "list" ? key : ["findings", state.project_id, "page"] }));
        await settle(() => !host.querySelector(".finding") && !host.querySelector('[name="finding_category"]'));
        expect(host.querySelector(".validation-run") === null).toBe(true);
        expect(host.textContent?.includes(t.validation.resultsRefreshUncertain)).toBe(false);
        read.mockRejectedValue(new ApiError(503, { status: 503, title: "Injected outage after refusal" }));
        await click(t.common.retry);
        await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
        expect(host.querySelector(".finding") === null).toBe(true);
        expect(host.querySelector('[name="finding_category"]') === null).toBe(true);
        read.mockImplementation(readPage);
        await click(t.common.retry);
        await settle(() => !!host.querySelector(".finding") && !!host.querySelector('[name="finding_category"]'));
      }
    }
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); read.mockRestore(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("hides actual correction value after injected refusal and failed retry in %s", async (locale) => {
  const id = Object.values(state.documents as Record<string, { document_id: string }>)[0].document_id;
  const fields = (await get(`/documents/${id}/fields`)).fields;
  const field = fields.find((value: { current_value: unknown; value_type: string }) => value.current_value != null && value.value_type === "decimal");
  expect(!!field).toBe(true);
  const pending: PendingReview = {
    type: "finding_review", session_id: "synthetic", evidence: [], model_suggestion: null,
    finding: { id: "synthetic", subject_key: "synthetic", rule_id: "synthetic", category: "requires_review", severity: "warning", explanation: "", expected: null, actual: null, details: {}, affected_fields: [], affected_lines: [], document_id: id, status: "open", version: 1, field_ids: [field.id], field_seqs: { [field.id]: field.review_seq } },
    allowed_decisions: ["correct"], suggested_action: { decision: "confirm", source: "rule" }, progress: { decisions_made: 0, open_in_queue: 1 },
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const documents = vi.spyOn(api, "documents").mockResolvedValue([{ id }] as Awaited<ReturnType<typeof api.documents>>);
  const read = vi.spyOn(api, "fields").mockResolvedValue(fields);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); }); };
  const submit = vi.fn();
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ReviewDecisionForm, { projectId: state.project_id, pending, busy: false, submit }))))); await flush();
    expect(!!host.querySelector('input[name="value"]')).toBe(true);
    read.mockRejectedValueOnce(new ApiError(403, { status: 403, title: "Synthetic refusal" }));
    await act(async () => client.invalidateQueries({ queryKey: ["review-fields"] })); await flush();
    expect(host.querySelector('input[name="value"]') === null).toBe(true);
    read.mockRejectedValueOnce(new ApiError(503, { status: 503, title: "Synthetic retry failure" }));
    await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent === dictionaries[locale].common.retry)!.click()); await flush();
    expect(host.querySelector('input[name="value"]') === null).toBe(true);
    await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(submit.mock.calls.length === 0).toBe(true);
    await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent === dictionaries[locale].common.retry)!.click()); await flush();
    expect(!!host.querySelector('input[name="value"]')).toBe(true);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); read.mockRestore(); documents.mockRestore(); vi.unstubAllGlobals(); }
});
