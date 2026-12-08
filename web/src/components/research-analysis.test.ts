import { apiErrorCopy } from "@/lib/api-error-copy";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api/client";
import type { AnalysisContrast, ResearchAnalysis } from "@/lib/api/research-types";
import { analysisMissing, ResearchAnalysisPanel, ResearchAnalysisResults } from "./research-analysis";

const accuracy = { analysis_variant: "ALL", doc_type: "contract", condition: "RU_S", field_name: "__macro__", n_docs: "2", accuracy: "0.123456789012", ci_low: "0", ci_high: "0.246913578024" };
const contrast = { analysis_variant: "ALL", doc_type: "contract", contrast_id: "S1", family: "primary", field_name: "__macro__", estimate_pp: "-12.345678901234", ci_low_pp: "-20", ci_high_pp: "0", B: "2000", bootstrap_seed: "1152921504606846975", p_boot: "0", p_holm: "0", decision: "pilot_not_confirmatory", n_docs: "2", n_neg: "1", n_zero: "1", n_pos: "0" };
const analysis: ResearchAnalysis = {
  run_id: "run", analysis_run_ids: ["analysis-all", "analysis-excl"], is_pilot: true, label: "PILOT - not confirmatory",
  scoring_version: "test-v1", analysis_plan_sha256: "a".repeat(64), code_commit: "commit", created_at: "2026-11-04T00:00:00Z", variants: ["ALL", "EXCL_INFRA"],
  condition_accuracy: [accuracy, { ...accuracy, doc_type: "boq", n_docs: "0", accuracy: "", ci_low: "", ci_high: "" }, { ...accuracy, analysis_variant: "EXCL_INFRA", accuracy: "0.987654321098" }, { ...accuracy, field_name: "contract_number", accuracy: "0.111111111111" }],
  contrasts: [contrast, { ...contrast, doc_type: "boq", estimate_pp: "", ci_low_pp: "", ci_high_pp: "", p_boot: "", p_holm: "", decision: "" }, { ...contrast, family: "exploratory", contrast_id: "X1", estimate_pp: "9.876543210987" }],
};
const render = (value = analysis) => renderToStaticMarkup(createElement(ResearchAnalysisResults, { analysis: value }));
const visible = (value = analysis) => render(value).split("<details")[0];

describe("persisted research results", () => {
  it("separates strata, selects ALL macro/primary, and never pools or rounds server cells", () => {
    const html = visible();
    expect(html).toContain("Договоры · Все вызовы"); expect(html).toContain("Сметы · Все вызовы");
    expect(html).toContain("0.123456789012"); expect(html).toContain("-12.345678901234");
    expect(html).not.toContain("0.987654321098"); expect(html).not.toContain("0.111111111111"); expect(html).not.toContain("9.876543210987");
    expect(html).toContain("<td>0</td>"); expect(html).toContain("<td>—</td>");
    expect(html).toContain("доля [0, 1]"); expect(html).toContain("п.п."); expect(html).toContain("Holm");
  });
  it("keeps pilot visibly non-confirmatory even if a server row says supported", () => {
    const html = visible({ ...analysis, contrasts: [{ ...contrast, decision: "supported" }] });
    expect(html).toContain("не подтверждают исследовательские гипотезы");
    expect(html).not.toContain("Гипотеза поддержана"); expect(html).toContain("Pilot: не подтверждающий анализ");
  });
  it("shows the actual server decision for a final without calculating significance", () => {
    const html = visible({ ...analysis, is_pilot: false, label: "FINAL", contrasts: [{ ...contrast, decision: "not_supported", p_holm: "0.000000000001" }] });
    expect(html).toContain("FINAL"); expect(html).toContain("Гипотеза не поддержана"); expect(html).not.toContain("Гипотеза поддержана");
  });
  it("reads the thesis_v1 p_holm_exploratory column when p_holm is absent", () => {
    const thesisRow: AnalysisContrast = { ...contrast, decision: "not_supported", p_holm_exploratory: "0.0424242424242" }; delete thesisRow.p_holm;
    const html = visible({ ...analysis, is_pilot: false, label: "FINAL", contrasts: [thesisRow] });
    expect(html).toContain("<td>0.0424242424242</td>");
  });
  it("includes provenance and all exact rows/seeds in escaped JSON without mutating the snapshot", () => {
    const value = { ...analysis, label: "<script>alert(1)</script>" };
    const original = structuredClone(value);
    const html = render(value);
    for (const token of ["test-v1", "analysis-all", "analysis-excl", "commit", "1152921504606846975", "0.987654321098", "9.876543210987"]) expect(html).toContain(token);
    expect(html).not.toContain("<script>"); expect(value).toEqual(original);
  });
  it("does not turn an empty analysis into a zero-accuracy result", () => {
    const html = render({ ...analysis, variants: [], condition_accuracy: [], contrasts: [] });
    expect(html).toContain("не содержит строк"); expect(html).not.toContain("<table");
  });
  it("supports an export with only EXCL_INFRA or per-field rows", () => {
    const html = visible({ ...analysis, variants: ["EXCL_INFRA"], condition_accuracy: [{ ...accuracy, analysis_variant: "EXCL_INFRA", field_name: "currency" }], contrasts: [] });
    expect(html).toContain("Договоры · Без ошибок инфраструктуры · Валюта"); expect(html).toContain("Для выбранного поля и семейства нет контрастов");
  });
  it.each(["https://qurylys.local/problems/analysis-not-found", "urn:qurylys:analysis-not-found"])("recognizes only the explicit missing-analysis problem: %s", (type) => {
    expect(analysisMissing(new ApiError(404, { status: 404, title: "Missing", type }))).toBe(true);
  });
  it.each([new Error("offline"), new ApiError(404, { status: 404, title: "Run not found", type: "urn:qurylys:not-found" }), new ApiError(404, { status: 404, title: "Stale API", type: "urn:qurylys:http-404" }), new ApiError(409, { status: 409, title: "Export modified", type: "urn:qurylys:analysis-export-unavailable" })])("does not hide a transport/export/run error as missing results: %s", (error) => {
    expect(analysisMissing(error)).toBeFalsy();
  });
  it("refuses a mismatched run response and never renders its metric table", () => {
    const client = new QueryClient();
    client.setQueryData(["research-analysis", "other-run"], analysis);
    const html = renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(ResearchAnalysisPanel, { runId: "other-run" })));
    expect(html).toContain("анализ другого прогона"); expect(html).not.toContain("<table");
  });
  it("renders no-analysis separately and suppresses cached results after an integrity failure", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(["research-analysis", "run"], analysis);
    const query = client.getQueryCache().find({ queryKey: ["research-analysis", "run"] })!;
    query.setState({ status: "error", error: new ApiError(409, { status: 409, title: "Analysis export missing or modified", type: "urn:qurylys:analysis-export-unavailable" }) });
    const panel = () => renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(ResearchAnalysisPanel, { runId: "run" })));
    expect(panel()).toContain(apiErrorCopy({ status: 409, title: "Analysis export missing or modified" }, "ru")); expect(panel()).not.toContain("<table"); expect(panel()).not.toContain("Анализ ещё не выполнен");
    query.setState({ status: "error", error: new ApiError(404, { status: 404, title: "No analysis", type: "urn:qurylys:analysis-not-found" }) });
    expect(panel()).toContain("Анализ ещё не выполнен"); expect(panel()).toContain("outcome=ok не являются показателями точности"); expect(panel()).not.toContain("<table");
  });
});
