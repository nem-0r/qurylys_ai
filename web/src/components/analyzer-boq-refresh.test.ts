// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import { line, pages } from "@/lib/boq-test-fixture";
import { dictionaries } from "@/lib/locale-store";
import { AnalyzerDocument } from "./analyzer-page";
import { LocalePreview } from "./i18n-provider";

vi.mock("./use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "/synthetic.pdf" }, retry: vi.fn() }) }));
vi.mock("./pdf-viewer", () => ({ PdfViewer: () => null }));

it.each(["ru", "kk"] as const)("retains BoQ page, source controls and focus through a failed refresh in %s", async (locale) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const key = ["boq-lines", "doc", "job", "COMPLETED"];
  const data = { extraction_run_id: "run", lines: Array.from({ length: 205 }, (_, i) => ({ ...line, id: `row-${i}`, row_index: i, description: `Synthetic row ${i}` })) };
  client.setQueryData(["document", "doc"], { id: "doc", doc_type: "boq", project_id: "p", filename_original: "synthetic.pdf" });
  client.setQueryData(["jobs", "doc"], [{ id: "job", status: "COMPLETED" }]);
  client.setQueryData(["job", "job"], { id: "job", status: "COMPLETED" });
  client.setQueryData(["pages", "doc", "job", "COMPLETED"], pages);
  client.setQueryData(["fields", "doc", "job", "COMPLETED"], []);
  client.setQueryData(key, data);
  const read = vi.spyOn(api, "boqLines").mockRejectedValue(new Error("Synthetic read failure"));
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const t = dictionaries[locale];
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id: "doc", fieldId: null, source: {} })))));
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === t.ui.nextPage)!.click());
    const row = host.querySelector(".boq-line")!;
    expect(row.textContent).toContain("Synthetic row 100");
    const input = host.querySelector<HTMLInputElement>('[name="boq-result-page"]')!;
    input.focus();
    await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); }); await flush();
    expect(host.querySelector(".boq-line")).toBe(row);
    expect(document.activeElement).toBe(input);
    expect(host.textContent).toContain(locale === "kk" ? "Сақталған жолдар ескірген болуы мүмкін" : "Сохранённые строки могут быть устаревшими");
    expect(host.querySelectorAll(".boq-sources button").length).toBeGreaterThan(0);
    read.mockResolvedValue({ ...data, lines: data.lines.map((item) => ({ ...item, description: `Refreshed ${item.row_index}` })) });
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === t.common.retry)!.click()); await flush();
    expect(host.textContent).toContain("Refreshed 100");
    expect(host.querySelector(".boq-line")).toBe(row);
    expect(document.activeElement).toBe(host.querySelector(".fields-panel"));
    expect(read).toHaveBeenCalledTimes(2);
    expect(host.textContent).not.toContain(locale === "kk" ? "Сақталған жолдар ескірген болуы мүмкін" : "Сохранённые строки могут быть устаревшими");
    // A new extraction remains a new snapshot and starts at the first page.
    await act(async () => client.setQueryData(key, { ...data, extraction_run_id: "new-run" })); await flush();
    expect(host.querySelector(".boq-line")?.textContent).toContain("Synthetic row 0");
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("retains BoQ page through failed document metadata refresh in %s", async (locale) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const key = ["document", "doc"];
  const data = { extraction_run_id: "run", lines: Array.from({ length: 205 }, (_, i) => ({ ...line, id: `row-${i}`, row_index: i, description: `Synthetic row ${i}` })) };
  client.setQueryData(["document", "doc"], { id: "doc", doc_type: "boq", project_id: "p", filename_original: "synthetic.pdf" });
  client.setQueryData(["jobs", "doc"], [{ id: "job", status: "COMPLETED" }]);
  client.setQueryData(["job", "job"], { id: "job", status: "COMPLETED" });
  client.setQueryData(["pages", "doc", "job", "COMPLETED"], pages);
  client.setQueryData(["fields", "doc", "job", "COMPLETED"], []);
  client.setQueryData(["boq-lines", "doc", "job", "COMPLETED"], data);
  const read = vi.spyOn(api, "document").mockRejectedValue(new Error("Synthetic read failure"));
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const t = dictionaries[locale];
  const flush = async () => { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnalyzerDocument, { id: "doc", fieldId: null, source: {} })))));
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === t.ui.nextPage)!.click());
    const row = host.querySelector(".boq-line")!;
    expect(row.textContent).toContain("Synthetic row 100");
    const input = host.querySelector<HTMLInputElement>('[name="boq-result-page"]')!;
    input.focus();
    await act(async () => { await client.refetchQueries({ queryKey: key, exact: true }); }); await flush();
    expect(host.querySelector(".boq-line")).toBe(row);
    expect(document.activeElement).toBe(input);
    expect(host.textContent).toContain(locale === "kk" ? "Құжат туралы мәліметтерді жаңарту мүмкін болмады" : "Не удалось обновить сведения о документе");
    expect(host.querySelectorAll(".boq-sources button").length).toBeGreaterThan(0);
    read.mockResolvedValue(client.getQueryData(key)!);
    await act(async () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === t.common.retry)!.click()); await flush();
    expect(host.textContent).toContain("Synthetic row 100");
    expect(host.querySelector(".boq-line")).toBe(row);
    expect(document.activeElement).toBe(host.querySelector(".fields-panel"));
    expect(read).toHaveBeenCalledTimes(2);
    expect(host.textContent).not.toContain(locale === "kk" ? "Құжат туралы мәліметтерді жаңарту мүмкін болмады" : "Не удалось обновить сведения о документе");
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
