// @vitest-environment jsdom
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { dictionaries } from "@/lib/locale-store";
import { enumLabel, callLabel, conditionLabel, reviewReasonLabel } from "@/lib/enum-label";
import { CONDITIONS, type ResearchCall, type ResearchAnalysis } from "@/lib/api/research-types";
import type { JobStatus, FindingsPage, Finding, ExtractedField } from "@/lib/api/types";
import { line } from "@/lib/boq-test-fixture";
import { LocalePreview } from "./i18n-provider";
import { JobBadge, CallBadge, MethodBadge } from "./ui/badge";
import { DocumentsList } from "./documents-list";
import { CallDetails } from "./research-page";
import { ResearchAnalysisResults } from "./research-analysis";
import { ValidationResults } from "./validation-page";
import { BoqLineCard } from "./boq-lines";
import { FieldCard } from "./field-card";
import { FieldReviewHistory } from "./field-review-history";
import { ToolTimeline } from "./chat-answer";

const field: ExtractedField = { id: "field", field_name: "future_field", value_type: "future_type", method: "future_method", validation_status: "future_validation" as ExtractedField["validation_status"], raw_value: "Source text", normalized_value: "12.3400", current_value: "12.3400", candidate_value: null, review_seq: 0, reviews: [], evidence_status: "unlocated", evidence: [], uncalibrated_confidence: null, rule_id: null };
const call: ResearchCall = { id: "call", order_position: 0, sample_ref: "Synthetic sample", condition: "KZ_VARIANT", repetition_index: 0, status: "terminal", attempts: 1, outcome: "invalid_json", failure_kind: "model", finish_reason: "length", error: "Original error message", raw_text: '{"status":"invalid_json","amount":"12.3400"}' };
function fragment(child: ReactNode, locale: "ru" | "kk", client?: QueryClient) {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(createElement(LocalePreview, { locale }, client ? createElement(QueryClientProvider, { client }, child) : child));
  return host;
}

describe("safe enum labels", () => {
  it.each(["future_value", "constructor", "__proto__", "toString", "", null, undefined])("uses a safe label for unmapped %s", (value) => {
    expect(enumLabel({ known: "Известно" }, value, "Не определено")).toBe("Не определено");
  });
});
describe.each(["ru", "kk"] as const)("%s enum presentation", (locale) => {
  const t = dictionaries[locale];
  it("retains filenames while translating unknown language and document type", () => {
    const client = new QueryClient();
    try {
      client.setQueryData(["documents", "project"], [{ id: "d", filename_original: "unknown-contract.pdf", doc_type: "future_doc_type", language: "unknown" }]);
      client.setQueryData(["jobs", "d"], []);
      const row = fragment(createElement(DocumentsList, { projectId: "project" }), locale, client).querySelector("tbody tr")!;
      expect(row.querySelectorAll("td")[1].textContent).toBe(t.ui.unknownLanguage);
      expect(row.textContent).toContain(t.ui.unknownDocType);
      expect(row.textContent).toContain("unknown-contract.pdf");
      expect(row.textContent).not.toContain("future_doc_type");
    } finally { client.clear(); }
  });
  it("covers all research conditions and stored-analysis aliases", () => {
    const aliases = ["RU_S", "RU_V", "KZ_S", "KZ_V", "MIX_S", "MIX_V"];
    for (const [i, value] of CONDITIONS.entries()) {
      expect(conditionLabel(value, t)).toBe(t.enums.conditions[value]);
      expect(conditionLabel(aliases[i], t)).toBe(t.enums.conditions[value]);
    }
    expect(conditionLabel("constructor", t)).toBe(t.ui.unknownCondition);
    expect(conditionLabel("future_condition", t)).toBe(t.ui.unknownCondition);
  });
  it.each(["future_status", "constructor", "__proto__"])("renders unknown badges neutrally without crashing on %s", (unknown) => {
    const host = fragment(createElement("div", null, createElement(JobBadge, { status: unknown as JobStatus }), createElement(CallBadge, { value: unknown }), createElement(MethodBadge, { method: unknown })), locale);
    expect(host.querySelectorAll(".badge-neutral")).toHaveLength(3);
    expect(host.querySelectorAll("svg")).toHaveLength(3);
    expect(host.textContent).toBe(t.ui.unknownStatus + t.ui.unknownResult + t.ui.unknownMethod);
    expect(host.querySelector("[data-live]")).toBeNull();
  });
  it("translates call inspector facts while retaining exact raw output and identifiers", () => {
    const original = structuredClone(call);
    const host = fragment(createElement(CallDetails, { call }), locale);
    const facts = host.querySelector("dl")!.textContent!;
    for (const label of [t.enums.conditions.KZ_VARIANT, t.ui.callTerminal, t.ui.callInvalidJson, t.enums.failureKind.model, t.enums.finishReason.length]) expect(facts).toContain(label);
    for (const code of ["KZ_VARIANT", "invalid_json", "terminal", "length"]) expect(facts).not.toContain(code);
    expect(host.querySelector("pre.research-json")?.textContent).toBe(call.raw_text);
    expect(facts).toContain(call.id); expect(facts).not.toContain(call.error);
    expect(host.querySelector("details pre")?.textContent).toBe(call.error);
    expect(call).toEqual(original);
    const unknown = fragment(createElement(CallDetails, { call: { ...call, condition: "future_condition" as ResearchCall["condition"], outcome: "future_outcome" as ResearchCall["outcome"], failure_kind: "future_failure", finish_reason: "future_finish" } }), locale);
    expect(unknown.querySelector("dl")?.textContent).not.toMatch(/future_/);
    expect(unknown.textContent).toContain(t.ui.unknownCondition);
    expect(unknown.textContent).toContain(t.ui.unknownReason);
    expect(callLabel(null, t)).toBe(t.ui.noOutcome);
    expect(callLabel("future_outcome", t)).not.toBe(t.ui.noOutcome);
  });
  it("labels field enums and review reasons while retaining values and comments", () => {
    const client = new QueryClient();
    try {
      const host = fragment(createElement(FieldCard, { field, documentId: "d", active: false, onSource: () => {} }), locale, client);
      for (const label of [t.ui.unknownField, t.ui.unknownType, t.ui.unknownMethod, t.ui.unknownStatus]) expect(host.textContent).toContain(label);
      expect(host.textContent).not.toMatch(/future_/);
      const reviewed = { ...field, review_seq: 1, reviews: [{ id: "review", field_id: field.id, seq: 1, action: "correct" as const, corrected_value: "12.3400", resulting_value: "12.3400", reason_code: "ocr_error", comment: "ocr_error is my original comment", reviewer: "synthetic", created_at: "2026-11-04T00:00:00Z" }] };
      const history = fragment(createElement(FieldReviewHistory, { field: reviewed, documentId: "d" }), locale, client);
      expect(history.textContent).toContain(t.ui.ocrError);
      expect(history.textContent).toContain(reviewed.reviews[0].comment);
      expect(reviewReasonLabel("future_reason", t)).toBe(t.ui.unknownReason);
    } finally { client.clear(); }
  });
  it("keeps unknown findings, server counts and source explanations", () => {
    const finding = { ...({} as Finding), id: "f", category: "future_category", severity: "future_severity", status: "future_status", explanation: "future_category is source text", affected_fields: ["future_field"], affected_lines: [], affected_field_ids: [], document_id: null, evidence: [], expected: null, actual: null, rule_id: "custom-rule", provenance: "rule" };
    const data = { run: { id: "r", status: "future_run", rules_version: "1" }, counts: { total: 4, by_status: { future_status: 4 } }, items: [finding] } as unknown as FindingsPage;
    const host = fragment(createElement(ValidationResults, { data }), locale);
    expect([...host.querySelectorAll("h2")].map((node) => node.textContent)).toContain(t.ui.unknownCategory);
    expect(host.querySelector(".finding-top")?.textContent).toBe(t.ui.unknownCategory + t.ui.unknownStatus);
    expect(host.querySelector(".finding-top .badge-neutral")).not.toBeNull();
    expect(host.querySelector("[data-count]")?.getAttribute("data-count")).toBe("4");
    expect(host.textContent).toContain(finding.explanation);
  });
  it("translates BoQ metadata while keeping source cells verbatim", () => {
    const host = fragment(createElement(BoqLineCard, { line: { ...line, table_mode: "borderless" }, onSource: () => {} }), locale);
    expect(host.querySelector(".boq-raw")?.textContent).toContain(t.analyzer.methods.rule);
    expect(host.querySelector(".boq-raw")?.textContent).toContain(t.enums.tableMode.borderless);
    expect(host.querySelector(".boq-description")?.textContent).toBe(line.description);
    const unknown = fragment(createElement(BoqLineCard, { line: { ...line, method: "future_method", table_mode: "future_mode", row_kind: "future_kind", parse_flags: ["future_flag"] }, onSource: () => {} }), locale);
    expect(unknown.textContent).not.toMatch(/future_(method|mode|kind)/);
    expect(unknown.textContent).toContain(t.ui.unknownMethod);
    expect(unknown.textContent).toContain(`${t.boq.unknownFlag}: future_flag`);
  });
  it("translates assistant outcomes without appending raw status codes", () => {
    const host = fragment(createElement(ToolTimeline, { trace: [{ tool: "synthetic-tool", args: {}, status: "ok", duration_ms: 1, result_summary: "Source summary" }] }), locale);
    expect(host.querySelector(".badge")?.textContent).toBe(t.assistant.statuses.ok);
    expect(host.textContent).not.toContain("(ok)");
  });
  it("localizes analysis cells and options while preserving protocol values and precision", () => {
    const analysis: ResearchAnalysis = { run_id: "r", analysis_run_ids: ["a"], is_pilot: false, label: "Source label", scoring_version: "v1", analysis_plan_sha256: "hash", code_commit: null, created_at: "2026-11-04", variants: ["ALL"], condition_accuracy: [{ analysis_variant: "ALL", doc_type: "contract", field_name: "__macro__", condition: "RU_S", n_docs: "2", accuracy: "0.123456789012", ci_low: "", ci_high: "1" }], contrasts: [] };
    const original = structuredClone(analysis);
    const host = fragment(createElement(ResearchAnalysisResults, { analysis }), locale);
    expect(host.querySelector('option[value="ALL"]')?.textContent).toBe(t.enums.analysisVariant.ALL);
    expect(host.querySelector("tbody td")?.textContent).toBe(t.enums.conditions.RU_STANDARD);
    expect(host.querySelector("tbody")?.textContent).toContain("0.123456789012");
    expect(JSON.parse(host.querySelector("pre")!.textContent!)).toEqual(original);
    expect(analysis).toEqual(original);
  });
});
