// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { researchApi } from "@/lib/api/research";
import { ApiError } from "@/lib/api/client";
import type { ResearchAnalysis } from "@/lib/api/research-types";
import { LocalePreview } from "./i18n-provider";
import { ResearchExports } from "./research-analysis";

const analysis: ResearchAnalysis = { run_id: "run", analysis_run_ids: ["analysis"], is_pilot: true, label: "PILOT", scoring_version: "v", analysis_plan_sha256: "a", code_commit: "abc", created_at: "2026-01-01", variants: [], condition_accuracy: [], contrasts: [], exports: ["analysis.json", "condition_accuracy.csv", "../private.pdf"] };
let host: HTMLDivElement, root: Root;
const saved: { name: string; href: string }[] = [];
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const NativeURL = URL;
  vi.stubGlobal("URL", class extends NativeURL {
    static createObjectURL = vi.fn(() => "blob:export");
    static revokeObjectURL = vi.fn();
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push({ name: this.download, href: this.href }); });
  host = document.createElement("div"); document.body.append(host); root = createRoot(host); saved.length = 0;
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
async function show(locale: "ru" | "kk", value = analysis) {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(ResearchExports, { analysis: value }))));
}
describe.each(["ru", "kk"] as const)("%s persisted exports", (locale) => {
  it("offers only recorded allowlisted files and downloads a pinned snapshot on explicit click", async () => {
    const spy = vi.spyOn(researchApi, "downloadExport").mockResolvedValue(new Blob(["exact"], { type: "text/csv" }));
    await show(locale);
    expect(host.textContent).toContain(locale === "ru" ? "Скачать результаты" : "Нәтижелерді жүктеу");
    expect(host.textContent).not.toContain("../private.pdf");
    expect(spy).not.toHaveBeenCalled();
    const button = [...host.querySelectorAll("button")].find((item) => item.textContent?.includes("condition_accuracy.csv"))!;
    await act(async () => button.click());
    expect(spy).toHaveBeenCalledExactlyOnceWith("run", "condition_accuracy.csv", "analysis");
    expect(saved).toEqual([{ name: "qurylys-run-condition_accuracy.csv", href: "blob:export" }]);
  });
  it("shows unavailable artifacts honestly without invented download links", async () => {
    await show(locale, { ...analysis, exports: undefined });
    expect(host.querySelector("button")).toBeNull();
    expect(host.textContent).toContain(locale === "ru" ? "нет зарегистрированных файлов" : "файлдар тіркелмеген");
  });
  it("shows a localized failure without creating an empty file", async () => {
    vi.spyOn(researchApi, "downloadExport").mockRejectedValue(new ApiError(409, { title: "Modified", status: 409, type: "urn:qurylys:analysis-export-unavailable" }));
    await show(locale);
    await act(async () => host.querySelector<HTMLButtonElement>("button")!.click());
    expect(host.querySelector('[role="alert"]')).not.toBeNull();
    expect(saved).toHaveLength(0);
    expect(host.textContent).not.toContain("Modified");
  });
});
