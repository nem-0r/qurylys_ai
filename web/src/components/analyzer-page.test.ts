import { apiErrorCopy } from "@/lib/api-error-copy";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { line, pages } from "@/lib/boq-test-fixture";
import { ApiError } from "@/lib/api/client";
import { LocalePreview } from "./i18n-provider";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { AnalyzerDocument } from "./analyzer-page";
import { PdfViewer } from "./pdf-viewer";
import type { ExtractedField } from "@/lib/api/types";
import type { CitationLocation } from "@/lib/chat";

vi.mock("./use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "/synthetic.pdf" }, retry: vi.fn() }) }));
vi.mock("./pdf-viewer", () => ({ PdfViewer: vi.fn(() => null) }));

function render({ kind = "boq", state = "success", jobStatus = "COMPLETED", cancelRequested = false, jobsError = false, jobErrorStatus, linkedRow = false, lineId, source = {}, pageMetadata = pages, pagesError = false, fieldId = null, fieldsState = "success", cachedFields = [], locale = "ru", boqCache = "rows" }: {
  kind?: string; state?: "success" | "error" | "pending";
  jobStatus?: import("@/lib/api/types").JobStatus; cancelRequested?: boolean; jobsError?: boolean; jobErrorStatus?: number; linkedRow?: boolean; lineId?: string;
  fieldId?: string | null; fieldsState?: "success" | "pending" | "error"; locale?: Locale;
  cachedFields?: ExtractedField[]; source?: CitationLocation; pageMetadata?: import("@/lib/api/types").DocumentPage[]; pagesError?: boolean;
  boqCache?: "rows" | "empty" | "none";
} = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, retryOnMount: false } } });
  const id = "doc";
  const job = { id: "job", status: jobStatus, cancel_requested: cancelRequested, document_id: id };
  client.setQueryData(["jobs", id], [job]);
  if (jobsError) client.getQueryCache().find({ queryKey: ["jobs", id] })!.setState({ status: "error", error: new Error("jobs unavailable") });
  client.setQueryData(["job", job.id], job);
  if (jobErrorStatus) client.getQueryCache().find({ queryKey: ["job", job.id] })!.setState({ status: "error", error: new ApiError(jobErrorStatus, { status: jobErrorStatus, title: "Synthetic job failure" }) });
  client.setQueryData(["document", id], { id, doc_type: kind, filename_original: "synthetic-boq.pdf" });
  client.setQueryData(["pages", id, job.id, job.status], pageMetadata);
  if (pagesError) client.getQueryCache().find({ queryKey: ["pages", id, job.id, job.status] })!.setState({ status: "error", error: new ApiError(503, { status: 503, title: "Metadata unavailable" }) });
  const fieldsKey = ["fields", id, job.id, job.status];
  if (fieldsState !== "pending") {
    client.setQueryData(fieldsKey, cachedFields);
    if (fieldsState === "error") client.getQueryCache().find({ queryKey: fieldsKey })!.setState({ status: "error", error: new Error("Synthetic unavailable") });
  }
  const key = ["boq-lines", id, job.id, job.status];
  if (state !== "pending") {
    client.setQueryData(key, { extraction_run_id: "run", lines: linkedRow ? Array.from({ length: 205 }, (_, i) => ({ ...line, id: `row-${i}`, row_index: i, description: `Synthetic row ${i}` })) : [line] });
    if (boqCache === "empty") client.setQueryData(key, { extraction_run_id: "run", lines: [] });
    if (state === "error") client.getQueryCache().find({ queryKey: key })!.setState({ ...(boqCache === "none" ? { data: undefined } : {}), status: "error", error: new ApiError(503, { status: 503, title: "BoQ temporarily unavailable" }) });
  }
  const html = renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(LocalePreview, { locale }, createElement(AnalyzerDocument, { id, fieldId, lineId, source }))));
  client.clear();
  return html;
}
describe("Analyzer BoQ integration", () => {
  it.each(["ru", "kk"] as const)("does not call a failed BoQ read an empty extraction in %s", (locale) => {
    const t = dictionaries[locale];
    for (const boqCache of ["empty", "none"] as const) {
      const html = render({ locale, state: "error", boqCache });
      expect(html).toContain(t.common.retry);
      expect(html).not.toContain(t.boq.noRows);
      expect(html).not.toContain(t.boq.notProcessed);
      expect(html).not.toContain('class="field-card boq-line');
      if (boqCache === "none") expect(html).not.toContain(t.analyzer.boqRefreshUncertain);
      else expect(html).toContain(t.analyzer.boqRefreshUncertain);
    }
  });
  it.each([
    { page: 2 },
    { page: 2, bbox: [0, 0, 99999, 99999] as const },
  ])("preserves explicit page-only navigation without borrowing linked row evidence: %j", (source) => {
    render({ linkedRow: true, lineId: "row-204", source });
    const props = vi.mocked(PdfViewer).mock.calls.at(-1)![0];
    expect(props.sourcePage).toBe(2);
    expect(props.evidence).toBeUndefined();
  });
  it("keeps the explicit page while citation dimensions are unavailable", () => {
    render({ linkedRow: true, lineId: "row-204", source: { page: 2, bbox: [10, 10, 20, 20] }, pageMetadata: [] });
    expect(vi.mocked(PdfViewer).mock.calls.at(-1)![0]).toMatchObject({ sourcePage: 2, evidence: undefined });
  });
  it("uses validated explicit geometry and falls back to the row only without an explicit page", () => {
    render({ linkedRow: true, lineId: "row-204", source: { page: 2, bbox: [10, 10, 20, 20] } });
    expect(vi.mocked(PdfViewer).mock.calls.at(-1)![0].evidence).toMatchObject({ page: 2, bbox: [10, 10, 20, 20] });
    render({ linkedRow: true, lineId: "row-204" });
    expect(vi.mocked(PdfViewer).mock.calls.at(-1)![0].evidence).toMatchObject({ page: line.page_no, bbox: line.row_bbox });
  });
  it.each([{ pageMetadata: [] }, { pageMetadata: pages }])("exposes page-metadata errors while preserving source intent and available rows: %j", ({ pageMetadata }) => {
    const html = render({ pagesError: true, pageMetadata, linkedRow: true, lineId: "row-204", source: { page: 2, bbox: [10, 10, 20, 20] } });
    expect(html).toContain("Не удалось загрузить сведения о страницах");
    expect(html).toContain("Повторить");
    expect(html).toContain("Synthetic row 204");
    expect(vi.mocked(PdfViewer).mock.calls.at(-1)![0].sourcePage).toBe(2);
  });
  it("shows rows from the cached live DTO in the document panel, without an empty contract-fields message", () => {
    const html = render();
    expect(html).toContain('aria-label="Строки сметы"');
    expect(html).toContain("Құрылыс");
    expect(html).toContain("Извлечение: <code>run</code>");
    expect(html).not.toContain("Извлечённых полей пока нет");
  });
  it("opens a linked row beyond the first 100 cards and tolerates a stale row link", () => {
    const html = render({ linkedRow: true, lineId: "row-204" });
    expect(html).toContain("Synthetic row 204");
    expect(html).not.toContain("Synthetic row 0<");
    expect(html).toContain("boq-line field-active");
    const stale = render({ linkedRow: true, lineId: "previous-run-row" });
    expect(stale).toContain("Synthetic row 0");
    expect(stale).not.toContain("boq-line field-active");
  });
  it("also shows actual table rows when the uploaded document kind was not BoQ", () => {
    expect(render({ kind: "unknown" })).toContain("Құрылыс");
  });
  it("offers retry on an endpoint error instead of claiming the table is empty", () => {
    const html = render({ state: "error" });
    expect(html).toContain(apiErrorCopy(undefined, "ru"));
    expect(html).toContain("Повторить");
    expect(html).not.toContain("строки сметы не найдены");
  });
  it("shows a loading state before the first table response", () => {
    const html = render({ state: "pending" });
    expect(html).toContain("Загрузка…");
    expect(html).not.toContain("ещё не выполнено");
  });
});

describe("Analyzer processing controls", () => {
  it("exposes cancellation and disables reprocessing while the real job is active", () => {
    const html = render({ jobStatus: "PROCESSING" });
    expect(html).toContain("Отменить обработку");
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Повторная обработка<\/button>/);
  });
  it("keeps cancellation pending until the backend supplies a terminal state", () => {
    const html = render({ jobStatus: "PROCESSING", cancelRequested: true });
    expect(html).toContain("Отмена запрошена");
    expect(html).not.toContain("Отменить обработку");
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Повторная обработка<\/button>/);
  });
  it("allows reprocessing after cancellation without a redundant analyzer link", () => {
    const html = render({ jobStatus: "CANCELLED", cancelRequested: true });
    expect(html).toMatch(/<button(?![^>]*disabled)[^>]*>Повторная обработка<\/button>/);
    expect(html).not.toContain("Открыть анализатор");
  });
  it("blocks new work and offers a retry when the latest-job lookup fails", () => {
    const html = render({ jobsError: true });
    expect(html).toContain(apiErrorCopy(undefined, "ru"));
    expect(html).toContain("Повторить");
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Повторная обработка<\/button>/);
  });
});


describe("Analyzer stale source links", () => {
  it.each(["ru", "kk"] as const)("explains a missing row or field in the current snapshot in %s", (locale) => {
    expect(render({ linkedRow: true, lineId: "previous-run-row", locale })).toContain(dictionaries[locale].analyzer.linkedLineMissing);
    expect(render({ linkedRow: true, lineId: "row-204", locale })).not.toContain(dictionaries[locale].analyzer.linkedLineMissing);
  });
  it.each(["ru", "kk"] as const)("explains a missing field in %s", (locale) => {
    expect(render({ fieldId: "previous-run-field", locale })).toContain(dictionaries[locale].analyzer.linkedFieldMissing);
  });
  it("does not call a pending or failed response a missing source", () => {
    for (const state of ["pending", "error"] as const) {
      const html = render({ lineId: "old", fieldId: "old", state, fieldsState: state });
      expect(html).not.toContain(dictionaries.ru.analyzer.linkedLineMissing);
      expect(html).not.toContain(dictionaries.ru.analyzer.linkedFieldMissing);
    }
  });
});

it.each(["ru", "kk"] as const)("retains cached contract cards after failed field refresh in %s", (locale) => {
  const field = { id: "cached", field_name: "contract_number", current_value: "SYNTHETIC-CACHED", normalized_value: "SYNTHETIC-CACHED", raw_value: "SYNTHETIC-CACHED", value_type: "string", candidate_value: null, evidence: [], evidence_status: "not_found", method: "rule", validation_status: "unchecked", review_seq: 0, reviews: [] } as unknown as ExtractedField;
  const html = render({ kind: "contract", fieldsState: "error", cachedFields: [field], locale });
  expect(html).toContain("SYNTHETIC-CACHED");
  expect(html).toContain(dictionaries[locale].common.retry);
});


it.each([401, 403])("blocks the analyzer on job HTTP %s while keeping a missing individual job distinct", (jobErrorStatus) => {
  const denied = render({ jobErrorStatus });
  expect(denied).not.toContain("Құрылыс");
  expect(denied).not.toContain("analyzer-document-bar");
  expect(denied).toContain(apiErrorCopy({ status: jobErrorStatus, title: "Synthetic job failure" }, "ru"));
});

it("retains document results when only an individual processing job is missing", () => {
  const html = render({ jobErrorStatus: 404 });
  expect(html).toContain("Құрылыс");
  expect(html).toContain("analyzer-document-bar");
});
