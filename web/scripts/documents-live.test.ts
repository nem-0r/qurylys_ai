/** Read-only mounted UI/BFF smoke over an existing project. No uploads or model calls. */
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { expect, it, vi } from "vitest";
import axe from "axe-core";
import { api, USE_MOCKS } from "../src/lib/api/client";
import { DocumentsList } from "../src/components/documents-list";
import { LocalePreview } from "../src/components/i18n-provider";
import { dictionaries } from "../src/lib/locale-store";

it("shows actual latest-job/index DTOs through the BFF without per-document requests", async () => {
  expect(USE_MOCKS).toBe(false);
  const baseURL = new URL(process.env.WEB_SMOKE_URL || "http://127.0.0.1:3121");
  expect(["localhost", "127.0.0.1"]).toContain(baseURL.hostname);
  expect(baseURL.protocol).toBe("http:");
  const projectId = process.env.WEB_DOCUMENTS_SMOKE_PROJECT;
  expect(projectId, "Set WEB_DOCUMENTS_SMOKE_PROJECT to an existing local project").toBeTruthy();
  const nativeFetch = globalThis.fetch;
  const requests: { path: string; status: number }[] = [];
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    expect(typeof input).toBe("string"); expect(String(input)).toMatch(/^\/api\/v1\//);
    const response = await nativeFetch(new URL(String(input), baseURL), init);
    requests.push({ path: String(input), status: response.status });
    return response;
  });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("main"); document.body.append(host);
  const root = createRoot(host);
  document.title = "Qurylys AI · project document smoke";
  const evidence: Record<string, unknown> = { project_id: projectId, base_url: baseURL.origin, checks: [], limits: "Mounted React and real BFF HTTP, read-only existing data. No browser layout/PDF/focus or whole-page contrast claim." };
  const directory = ".smoke/documents-live";
  await mkdir(directory, { recursive: true });
  try {
    const documents = await api.documents(projectId!);
    expect(documents.length, "Use a project with existing documents").toBeGreaterThan(0);
    expect(documents.length).toBeLessThanOrEqual(100);
    // Independently establish that the new aggregate matches actual job history.
    for (const document of documents) {
      expect(document).toHaveProperty("latest_job"); expect(document).toHaveProperty("index_status");
      const jobs = await api.jobs(document.id);
      expect(document.latest_job?.id ?? null).toBe(jobs[0]?.id ?? null);
      expect(document.latest_job?.status).toBe(jobs[0]?.status);
    }
    evidence.documents = documents.map(({ id, latest_job, index_status }) => ({ id, latest_job, index_status }));
    const requestStart = requests.length;
    const css = await readFile("src/app/globals.css", "utf8");
    for (const locale of ["ru", "kk"] as const) {
      document.documentElement.lang = locale;
      await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement("div", null, createElement("h1", null, "Qurylys AI"), createElement(DocumentsList, { projectId: projectId! }))))));
      for (let attempt = 0; !host.querySelector("tbody") && attempt < 100; attempt++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)); });
      expect(host.querySelectorAll("tr[data-document]")).toHaveLength(documents.length);
      for (const document of documents) {
        const row = [...host.querySelectorAll("tr[data-document]")].find((row) => row.getAttribute("data-document") === document.id)!;
        expect(row.textContent).toContain(document.filename_original);
        if (document.latest_job) expect(row.textContent).toContain(dictionaries[locale].jobs[document.latest_job.status]);
        expect(row.querySelector(".document-index .badge")).not.toBeNull();
      }
      for (const theme of ["light", "dark"] as const) {
        document.documentElement.dataset.theme = theme;
        let result!: axe.AxeResults;
        await act(async () => { result = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] }, rules: { "color-contrast": { enabled: false } } }); });
        (evidence.checks as unknown[]).push({ locale, theme, violations: result.violations, incomplete: result.incomplete });
        await writeFile(`${directory}/${locale}-${theme}.html`, `<!doctype html><html lang="${locale}" data-theme="${theme}"><head><meta charset="utf-8"><title>DOM evidence only</title><style>${css}</style></head><body><main>${host.innerHTML}</main></body></html>`);
        expect(result.violations).toEqual([]); expect(result.incomplete).toEqual([]);
      }
    }
    evidence.mounted_requests = requests.slice(requestStart);
    expect(requests.slice(requestStart).some((request) => /\/jobs(?:\/|$)/.test(request.path))).toBe(false);
    expect(requests.slice(requestStart).filter((request) => request.path.includes("/documents?")).length).toBe(Math.ceil(documents.length / 50));
  } finally {
    evidence.requests = requests;
    await writeFile(`${directory}/evidence.json`, JSON.stringify(evidence, null, 2));
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
}, 30000);
