import { apiErrorCopy } from "@/lib/api-error-copy";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DocumentRecord, Project } from "@/lib/api/types";
import { ApiError } from "@/lib/api/client";

const state = vi.hoisted(() => ({ requested: "b" as string | null, projectId: "project-a", pending: false }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(state.requested === null ? "" : `document=${state.requested}&page=2&bbox=10,20,30,40`),
}));
vi.mock("./providers", () => ({ useWorkspace: () => ({
  projectId: state.projectId, setProjectId: vi.fn(), isPending: state.pending, isError: false,
  projects: [{ id: "project-a" }, { id: "project-b" }] as Project[], refetch: vi.fn(),
}) }));
vi.mock("./use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" }, retry: vi.fn() }) }));
vi.mock("./pdf-viewer", () => ({ PdfViewer: ({ sourcePage, evidence }: { sourcePage?: number; evidence?: unknown }) => createElement("output", { "data-page": sourcePage }, JSON.stringify(evidence)) }));
import { AnalyzerPage } from "./analyzer-page";

const a: DocumentRecord = { id: "a", project_id: "project-a", filename_original: "A.pdf", doc_type: "contract", language: "ru", sha256: "synthetic", size_bytes: 100, page_count: 1, status: "COMPLETED", created_at: "2026-01-01" };
const b: DocumentRecord = { ...a, id: "b", project_id: "project-b", filename_original: "B.pdf" };
const clients: QueryClient[] = [];
afterEach(() => { clients.forEach((client) => client.clear()); clients.length = 0; state.requested = "b"; state.projectId = "project-a"; state.pending = false; });
function render({ target = "success", ownList = "success", errorStatus = 404 }: { errorStatus?: number; target?: "success" | "pending" | "error" | "refresh-error"; ownList?: "success" | "pending" | "error" | "missing" } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  clients.push(client);
  client.setQueryData(["documents", "project-a"], [a]);
  if (ownList !== "pending") {
    client.setQueryData(["documents", "project-b"], ownList === "missing" ? [] : [b]);
    if (ownList === "error") client.getQueryCache().find({ queryKey: ["documents", "project-b"] })!.setState({ status: "error", error: new Error("Document list unavailable") });
  }
  client.setQueryData(["document", "a"], a);
  if (target !== "pending") {
    client.setQueryData(["document", "b"], b);
    if (target === "error" || target === "refresh-error") client.getQueryCache().find({ queryKey: ["document", "b"] })!.setState({ status: "error", error: new ApiError(target === "refresh-error" ? 503 : errorStatus, { status: target === "refresh-error" ? 503 : errorStatus, title: "Synthetic document missing" }) });
  }
  for (const id of ["a", "b"]) {
    client.setQueryData(["jobs", id], []);
    client.setQueryData(["fields", id, undefined, undefined], []);
    client.setQueryData(["boq-lines", id, undefined, undefined], { extraction_run_id: null, lines: [] });
    client.setQueryData(["pages", id, undefined, undefined], [{ page_no: 2, width: 600, height: 800, rotation: 0, has_text_layer: true, is_probably_scanned: false }]);
  }
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(AnalyzerPage)));
}

describe("Analyzer document links across projects", () => {
  it("builds the document selector from the requested document's project", () => {
    const html = render();
    expect(html).toContain('<option value="b" selected="">B.pdf</option>');
    expect(html).not.toContain("A.pdf");
    expect(html).toContain('<span>B.pdf</span>');
  });
  it("does not show another project's selector while resolving the requested document", () => {
    const html = render({ target: "pending" });
    expect(html).toContain("Загрузка…");
    expect(html).not.toContain("A.pdf");
    expect(html).not.toContain("Извлечённых полей пока нет");
  });
  it.each([401, 403, 404])("blocks a cached document after definitive HTTP %s without falling back to another document", (errorStatus) => {
    const html = render({ target: "error", errorStatus });
    expect(html).toContain(apiErrorCopy({status:errorStatus,title:"Synthetic document missing"}, "ru"));
    expect(html).not.toContain("A.pdf");
    expect(html).not.toContain('<span>B.pdf</span>');
  });
  it("retains a matching selector option when the project list cache predates the upload", () => {
    const html = render({ ownList: "missing" });
    expect(html).toContain('<option value="b" selected="">B.pdf</option>');
    expect(html).not.toContain("A.pdf");
  });
  it("shows a project-list error alongside the valid requested document", () => {
    const html = render({ ownList: "error" });
    expect(html).toContain(apiErrorCopy(undefined, "ru"));
    expect(html).toContain('<span>B.pdf</span>');
    expect(html).not.toContain("A.pdf");
  });
  it("does not depend on the previously selected project when opening a deep link", () => {
    state.projectId = "";
    const html = render();
    expect(html).toContain('<span>B.pdf</span>');
    expect(html).not.toContain("Сначала создайте проект");
  });
  it("keeps ordinary navigation scoped to the selected project", () => {
    state.requested = null;
    const html = render();
    expect(html).toContain('<option value="a" selected="">A.pdf</option>');
    expect(html).not.toContain("B.pdf");
  });
  it("keeps a document available while its own project's list loads", () => {
    const html = render({ ownList: "pending" });
    expect(html).toContain('<span>B.pdf</span>');
    expect(html).not.toContain("A.pdf");
  });
  it("preserves the citation page and real page geometry when resolving a different project", () => {
    const html = render();
    expect(html).toContain('data-page="2"');
    expect(html).toContain('&quot;bbox&quot;:[10,20,30,40]');
    expect(html).toContain('&quot;pageWidth&quot;:600');
    expect(html).toContain('&quot;pageHeight&quot;:800');
  });
  it("treats an empty document parameter as ordinary project navigation", () => {
    state.requested = "";
    const html = render();
    expect(html).toContain('<option value="a" selected="">A.pdf</option>');
    expect(html).toContain('<span>A.pdf</span>');
  });
});

it("keeps a cached deep-linked document scoped to its own project during metadata outage", () => {
  const html = render({ target: "refresh-error" });
  expect(html).toContain('<span>B.pdf</span>');
  expect(html).toContain('<option value="b" selected="">B.pdf</option>');
  expect(html).not.toContain("A.pdf");
});
