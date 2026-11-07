// @vitest-environment jsdom
/** Opt-in GET-only local corpus UI check; never prints source text or changes data. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnalyzerDocument } from "../src/components/analyzer-page";
import { FieldCard } from "../src/components/field-card";
import { api } from "../src/lib/api/client";
import { BoqLines } from "../src/components/boq-lines";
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
console.info(JSON.stringify({ findings: first.counts.total, run: first.run?.id, sampledBoqRows: boq.lines.length }));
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
