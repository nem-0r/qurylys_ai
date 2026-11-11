import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Finding, FindingsPage } from "@/lib/api/types";
import { FINDING_CATEGORIES } from "@/lib/api/types";
import { findingSources, findingTransitions } from "@/lib/validation";
import { FindingSummary, FindingHistory } from "./finding-card";
import { ValidationResults } from "./validation-page";
import { LocalePreview } from "./i18n-provider";

const finding: Finding = {
  id: "f", project_id: "p", document_id: "contract", validation_run_id: "run", category: "arithmetic_mismatch",
  severity: "error", rule_id: "boq.line_arithmetic.v1", subject_key: "s", provenance: "Decimal",
  explanation: "Арифметическое расхождение <script>", expected: "9007199254740993.01", actual: "0.00", details: {},
  affected_fields: ["quantity", "line_total"], affected_lines: [2, 3], affected_field_ids: ["actual-uuid"], affected_boq_line_ids: ["row-uuid"],
  evidence: [
    { document_id: "contract/a", page_no: 2, bbox: [10, 20, 100, 40], label: "total", text: "x", page_width: 600, page_height: 800 },
    { document_id: "boq", page_no: 3, bbox: [20, 30, 100, 50], label: "row", text: "x", page_width: 600, page_height: 800 },
  ], status: "open", version: 1, previous_finding_id: null, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", events: [],
};
const page: FindingsPage = { items: [], next_cursor: null, counts: { total: 0, by_category: {}, by_severity: {}, by_status: {} }, run: { id: "run", project_id: "p", status: "completed", rules_version: "v1", counts: null, error: null, created_at: finding.created_at, finished_at: finding.created_at } };

describe("validation presentation", () => {
  it.each(["ru", "kk"] as const)("filters to the linked finding and provides a project-scoped way back in %s", (locale) => {
    const data = { ...page, items: [finding, { ...finding, id: "other", rule_id: "future", explanation: "Unrelated reason" }] };
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ValidationResults, { data, findingId: finding.id })));
    expect(html).toContain(finding.rule_id);
    expect(html).not.toContain("Unrelated reason");
    expect(html).toContain('/validation?project=p');
    const missing = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ValidationResults, { data, findingId: "missing" })));
    expect(missing).not.toContain(finding.rule_id);
    expect(missing).toContain(locale === "kk" ? "ескерту табылмады" : "Замечание не найдено");
  });
  it.each(["ru", "kk"] as const)("formats the main validation timestamp consistently in %s", (locale) => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ValidationResults, { data: page })));
    expect(html).toContain("01.01.2026"); expect(html.replace(/<[^>]*>/g, "")).not.toContain("2026-01-01");
  });
  it.each(["ru", "kk"] as const)("uses space-grouped large finding counts in %s", (locale) => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ValidationResults, {
      data: { ...page, counts: { ...page.counts, total: 10283 } },
    })));
    expect(html).toContain("10\u00a0283");
    expect(html).not.toContain("10,283");
  });
  it("renders backend severity, field names, row numbers and exact decimals, escaping document text", () => {
    const html = renderToStaticMarkup(createElement(FindingSummary, { finding }));
    expect(html).toContain("Ошибка");
    expect(html).toContain("Количество, Стоимость позиции");
    // API row indices 2 and 3 correspond to analyzer rows 3 and 4.
    expect(html).toContain("3, 4");
    expect(html).toContain("9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,01");
    expect(html).toContain("0,00");
    expect(html).toContain("boq.line_arithmetic.v1");
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("actual-uuid");
  });
  it("links every document source with its own page/bbox, deduplicating identical locations", () => {
    const sources = findingSources({ ...finding, evidence: [...finding.evidence, finding.evidence[0]] });
    expect(sources).toHaveLength(2);
    const params = sources.map((s) => new URL(s.href, "http://localhost").searchParams);
    expect(params.map((p) => p.get("document"))).toEqual(["contract/a", "boq"]);
    expect(params.map((p) => p.get("page"))).toEqual(["2", "3"]);
    expect(params[1].get("bbox")).toBe("20,30,100,50");
  });
  it("uses actual field IDs only for fallback links and permits project-level findings without sources", () => {
    expect(findingSources({ ...finding, evidence: [] })[0].href).toBe("/analyzer?document=contract&field=actual-uuid");
    expect(findingSources({ ...finding, evidence: [], document_id: null })).toEqual([]);
  });
  it("links an unambiguous BoQ row without assigning row IDs to cross-document sources", () => {
    const rowFinding = { ...finding, affected_field_ids: [], document_id: "boq", evidence: [finding.evidence[1]] };
    const params = new URL(findingSources(rowFinding)[0].href, "http://localhost").searchParams;
    expect(params.get("line")).toBe("row-uuid");
    expect(params.get("page")).toBe("3");
    expect(params.get("bbox")).toBe("20,30,100,50");
    expect(findingSources({ ...rowFinding, evidence: [] })[0].href).toBe("/analyzer?document=boq&line=row-uuid");
    for (const ambiguous of [
      { ...rowFinding, affected_boq_line_ids: ["one", "two"] },
      { ...rowFinding, evidence: finding.evidence },
      { ...rowFinding, affected_field_ids: ["field"] },
    ]) expect(findingSources(ambiguous).every((source) => !new URL(source.href, "http://localhost").searchParams.has("line"))).toBe(true);
  });
  it("does not put malformed coordinates in evidence links", () => {
    const sources = findingSources({ ...finding, evidence: [{ ...finding.evidence[0], bbox: [0, 0, NaN, 4] }] });
    expect(sources[0].href).toContain("page=2");
    expect(sources[0].href).not.toContain("bbox");
  });
  it("distinguishes never-run, failed and successful empty results", () => {
    const none = renderToStaticMarkup(createElement(ValidationResults, { data: { ...page, run: null } }));
    const failed = renderToStaticMarkup(createElement(ValidationResults, { data: { ...page, run: { ...page.run!, status: "failed", error: "rule group failed" } } }));
    const completed = renderToStaticMarkup(createElement(ValidationResults, { data: page }));
    expect(none).toContain("ещё не запускалась");
    expect(none).not.toContain("замечаний нет");
    expect(failed).not.toContain("rule group failed");
    expect(failed).toContain("Проверка не завершена");
    expect(failed).not.toContain("По выполненным правилам замечаний нет");
    expect(completed).toContain("По выполненным правилам замечаний нет");
  });
  it("shows all five API categories and retains findings in an unknown category", () => {
    const items = [...FINDING_CATEGORIES, "new_category"].map((category, i) => ({ ...finding, id: String(i), category, explanation: `case-${i}` }));
    const html = renderToStaticMarkup(createElement(ValidationResults, { data: { ...page, items } }));
    items.forEach((f) => expect(html).toContain(f.explanation));
    expect(html).not.toContain("new_category");
    expect(html).toContain("Другая категория");
  });
  it("renders append-only history as escaped text", () => {
    const html = renderToStaticMarkup(createElement(FindingHistory, { finding: { ...finding, events: [{ seq: 1, event_type: "status_changed", from_status: "open", to_status: "dismissed", actor: "local", comment: "<script>Комментарий</script>", created_at: finding.created_at }] } }));
    expect(html).toContain("Не рассмотрено → Отклонено");
    expect(html).toContain("local");
    expect(html).toContain("Комментарий");
    expect(html).not.toContain("<script>");
  });
  it("only offers supported transitions, keeping system resolution read-only", () => {
    expect(findingTransitions.open).toEqual(["confirmed", "dismissed"]);
    expect(findingTransitions.resolved_by_correction).toEqual(["open"]);
    Object.entries(findingTransitions).forEach(([status, targets]) => {
      expect(targets).not.toContain(status);
      expect(targets).not.toContain("resolved_by_correction");
    });
  });
});
