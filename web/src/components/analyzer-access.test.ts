// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import { apiErrorCopy } from "@/lib/api-error-copy";
import { line, pages } from "@/lib/boq-test-fixture";
import { dictionaries } from "@/lib/locale-store";
import { AnalyzerDocument, AnalyzerPage } from "./analyzer-page";
import { LocalePreview } from "./i18n-provider";

vi.mock("./use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "/synthetic.pdf" }, retry: vi.fn() }) }));
vi.mock("./pdf-viewer", () => ({ PdfViewer: () => createElement("div", { "data-testid": "pdf" }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), useSearchParams: () => new URLSearchParams("document=doc") }));
vi.mock("./providers", () => ({ useWorkspace: () => ({ projectId: "p", setProjectId: vi.fn(), isPending: false, isError: false }) }));

const endpoints = [
  { method: "document", key: ["document", "doc"] },
  { method: "fields", key: ["fields", "doc", "job", "COMPLETED"] },
  { method: "boqLines", key: ["boq-lines", "doc", "job", "COMPLETED"] },
  { method: "pages", key: ["pages", "doc", "job", "COMPLETED"] },
  { method: "jobs", key: ["jobs", "doc"] },
] as const;

const cases = [
  ...endpoints.map((endpoint) => ({ ...endpoint, view: "document" })),
  { method: "document", key: ["document", "doc"], view: "page" } as const,
].flatMap((endpoint) => [401, 403, 404].map((status) => ({ ...endpoint, status })));

it.each(cases)(
  "hides cached analyzer $view data when $method returns $status and restores it only after successful retry",
  async ({ method, key, status, view }) => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    client.setQueryData(["document", "doc"], { id: "doc", doc_type: "boq", project_id: "p", filename_original: "synthetic.pdf" });
    client.setQueryData(["documents", "p"], []);
    client.setQueryData(["jobs", "doc"], [{ id: "job", status: "COMPLETED" }]);
    client.setQueryData(["job", "job"], { id: "job", status: "COMPLETED" });
    client.setQueryData(["pages", "doc", "job", "COMPLETED"], pages);
    client.setQueryData(["fields", "doc", "job", "COMPLETED"], []);
    client.setQueryData(["boq-lines", "doc", "job", "COMPLETED"], { extraction_run_id: "run", lines: [line] });
    const data = client.getQueryData(key);
    const read = vi.spyOn(api, method).mockRejectedValue(new ApiError(status, { status, title: "Synthetic access failure" }));
    const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
    const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); };
    try {
      for (const locale of ["ru", "kk"] as const) {
        await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, view === "page" ? createElement(AnalyzerPage) : createElement(AnalyzerDocument, { id: "doc", fieldId: null, source: {} })))));
        if (locale === "ru") {
          expect(host.querySelector(".boq-line")).not.toBeNull();
          await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); }); await flush();
        }
        expect(host.textContent).toContain(apiErrorCopy({ status, title: "Synthetic access failure" }, locale));
        expect(host.querySelector(".boq-line")).toBeNull();
        expect(host.querySelector('[data-testid="pdf"]')).toBeNull();
        expect(host.textContent).not.toContain(dictionaries[locale].analyzer.reprocess);
      }
      // A server outage after refusal must not restore the cache.
      const retry = () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === dictionaries.kk.common.retry)!;
      const unrelated = method === "document" ? ["pages", "doc", "job", "COMPLETED"] : ["document", "doc"];
      await act(async () => { client.setQueryData(unrelated, client.getQueryData(unrelated)); }); await flush();
      expect(host.querySelector(".boq-line")).toBeNull();
      read.mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic outage after refusal" }));
      await act(async () => retry().click()); await flush();
      expect(host.querySelector(".boq-line")).toBeNull();
      read.mockResolvedValue(data as never);
      await act(async () => retry().click()); await flush();
      expect(host.querySelector(".boq-line")).not.toBeNull();
      expect(host.querySelector('[data-testid="pdf"]')).not.toBeNull();
      expect(read).toHaveBeenCalledTimes(3);
    } finally {
      await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
    }
  },
);
