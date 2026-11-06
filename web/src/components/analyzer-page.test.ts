import { apiErrorCopy } from "@/lib/api-error-copy";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { line, pages } from "@/lib/boq-test-fixture";
import { ApiError } from "@/lib/api/client";
import { AnalyzerDocument } from "./analyzer-page";

function render({ kind = "boq", state = "success", jobStatus = "COMPLETED", cancelRequested = false, jobsError = false }: {
  kind?: string; state?: "success" | "error" | "pending";
  jobStatus?: import("@/lib/api/types").JobStatus; cancelRequested?: boolean; jobsError?: boolean;
} = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const id = "doc";
  const job = { id: "job", status: jobStatus, cancel_requested: cancelRequested, document_id: id };
  client.setQueryData(["jobs", id], [job]);
  if (jobsError) client.getQueryCache().find({ queryKey: ["jobs", id] })!.setState({ status: "error", error: new Error("jobs unavailable") });
  client.setQueryData(["job", job.id], job);
  client.setQueryData(["document", id], { id, doc_type: kind, filename_original: "synthetic-boq.pdf" });
  client.setQueryData(["pages", id, job.id, job.status], pages);
  client.setQueryData(["fields", id, job.id, job.status], []);
  const key = ["boq-lines", id, job.id, job.status];
  if (state !== "pending") {
    client.setQueryData(key, { extraction_run_id: "run", lines: [line] });
    if (state === "error") client.getQueryCache().find({ queryKey: key })!.setState({ status: "error", error: new ApiError(503, { status: 503, title: "BoQ temporarily unavailable" }) });
  }
  const html = renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id, fieldId: null, source: {} })));
  client.clear();
  return html;
}
describe("Analyzer BoQ integration", () => {
  it("shows rows from the cached live DTO in the document panel, without an empty contract-fields message", () => {
    const html = render();
    expect(html).toContain('aria-label="Строки сметы"');
    expect(html).toContain("Құрылыс");
    expect(html).toContain("Извлечение: <code>run</code>");
    expect(html).not.toContain("Извлечённых полей пока нет");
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
