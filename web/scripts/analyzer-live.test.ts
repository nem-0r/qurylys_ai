/** Read-only transport/component smoke over an existing synthetic smoke project. */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { mkdir, writeFile } from "node:fs/promises";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { api, API_URL, USE_MOCKS } from "../src/lib/api/client";
import type { Project } from "../src/lib/api/types";
import { LocalePreview } from "../src/components/i18n-provider";
import { dictionaries } from "../src/lib/locale-store";

const state = vi.hoisted(() => ({ requested: "", projectId: "", projects: [] as Project[] }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams({ document: state.requested, page: "1" }),
}));
vi.mock("../src/components/providers", () => ({ useWorkspace: () => ({
  projectId: state.projectId, projects: state.projects, setProjectId: vi.fn(),
  isPending: false, isError: false, refetch: vi.fn(),
}) }));
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: undefined, retry: vi.fn() }) }));
vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: () => null }));
import { AnalyzerPage } from "../src/components/analyzer-page";

it("resolves real synthetic documents to their own project despite a different active project", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const projectId = process.env.WEB_ANALYZER_SMOKE_PROJECT;
  expect(projectId, "Set WEB_ANALYZER_SMOKE_PROJECT to an existing review smoke project's ID").toBeTruthy();
  const project = await api.project(projectId!);
  expect(project.name).toBe("Review session web smoke (synthetic)");
  expect(project.description).toBe("Synthetic fixture smoke; no hosted calls");
  const projects = await api.projects();
  const other = projects.find((item) => item.id !== project.id);
  expect(other, "The read-only cross-project check needs another existing project").toBeTruthy();
  state.projects = projects;
  state.projectId = other!.id;
  const documents = await api.documents(project.id);
  expect(documents.map((document) => document.filename_original).sort()).toEqual(["boq_ru_arith_error.pdf", "contract_ru_boq.pdf"]);
  const cases = [];
  for (const listed of documents) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    try {
      const [document, jobs, fields, pages, boq] = await Promise.all([
        api.document(listed.id), api.jobs(listed.id), api.fields(listed.id), api.pages(listed.id), api.boqLines(listed.id),
      ]);
      expect(document.project_id).toBe(project.id);
      state.requested = document.id;
      const latest = jobs[0];
      client.setQueryData(["document", document.id], document);
      client.setQueryData(["documents", project.id], documents);
      // A cached empty/default project must never hide the deep-linked selector.
      client.setQueryData(["documents", other!.id], []);
      client.setQueryData(["jobs", document.id], jobs);
      if (latest) client.setQueryData(["job", latest.id], latest);
      const suffix = [document.id, latest?.id, latest?.status];
      client.setQueryData(["fields", ...suffix], fields);
      client.setQueryData(["pages", ...suffix], pages);
      client.setQueryData(["boq-lines", ...suffix], boq);
      const snapshot = JSON.stringify({ document, fields, pages, boq });
      for (const locale of ["ru", "kk"] as const) {
        const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnalyzerPage))));
        expect(html).toContain(`<option value="${document.id}" selected="">${document.filename_original}</option>`);
        expect(html).toContain(`<span>${document.filename_original}</span>`);
        expect(html).toContain(dictionaries[locale].analyzer.title);
        expect(html).toContain(dictionaries[locale].analyzer.reprocess);
        expect(html).not.toContain(dictionaries[locale].analyzer.noDocuments);
        expect(JSON.stringify({ document, fields, pages, boq })).toBe(snapshot);
        cases.push({ locale, document_id: document.id, project_id: document.project_id, active_project_id: other!.id, fields: fields.length, boq_lines: boq.lines.length, job_status: latest?.status });
      }
    } finally { client.clear(); }
  }
  await mkdir(new URL("../.smoke/", import.meta.url), { recursive: true });
  await writeFile(new URL("../.smoke/analyzer-api-smoke.json", import.meta.url), JSON.stringify({ cases, checks: "Read-only real HTTP on 8001 and cached-DTO AnalyzerPage rendering. No uploads, processing, model calls or data edits. Browser interaction, workspace effect and PDF rendering are not verified." }, null, 2));
}, 30_000);
