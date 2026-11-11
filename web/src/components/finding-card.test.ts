import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Finding } from "@/lib/api/types";
import { FindingSummary, FindingHistory } from "./finding-card";
import { LocalePreview } from "./i18n-provider";
import { dictionaries } from "@/lib/locale-store";
const finding: Finding = {
  id: "f", project_id: "p", document_id: null, validation_run_id: "r", category: "requires_review", severity: "warning",
  rule_id: "compare.contract_boq_total.v1", subject_key: "s", provenance: "Decimal", explanation: "Исходный серверный текст <script>",
  expected: "1153600.000000", actual: "1120000.00", details: { vat_rate_certain: false, variants: [{ label: "итог ведомости с НДС без НДС 12%", value: "1030000.000000", matched: false }] },
  affected_fields: ["total_amount"], affected_lines: [], affected_field_ids: [], affected_boq_line_ids: [], evidence: [],
  status: "open", version: 1, previous_finding_id: null, created_at: "2026-11-04T12:34:56Z", updated_at: "2026-11-04T12:34:56Z", events: [],
};
describe.each(["ru", "kk"] as const)("%s finding cards", (locale) => {
  it("uses the same one-based row numbers as the analyzer without changing API indices", () => {
    const indices = [0, 99, 1000];
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(FindingSummary, { finding: { ...finding, affected_lines: indices } })));
    const rows = html.split(`<dt>${dictionaries[locale].validation.lines}</dt><dd>`)[1]?.split("</dd>")[0];
    expect(rows).toBe("1, 100, 1\u00a0001");
    expect(indices).toEqual([0, 99, 1000]);
  });
  it("localizes comparison and VAT variant labels while preserving source separately", () => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(FindingSummary, { finding })));
    expect(html).toContain(locale === "kk" ? "Қолданылатын ҚҚС" : "Применимая ставка НДС");
    expect(html).toContain(locale === "kk" ? "Сервердің бастапқы түсіндірмесі" : "Исходное объяснение сервера");
    expect(html).toContain("Исходный серверный текст &lt;script&gt;");
    expect(html).not.toContain("с НДС без НДС"); expect(html).not.toContain("<script>");
    expect(html).toContain("1\u00a0153\u00a0600,00"); expect(html).not.toContain("1\u00a0153\u00a0600,000000");
  });
  it("labels unknown rule output as untranslated original data", () => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(FindingSummary, { finding: { ...finding, rule_id: "future.v1", details: {} } })));
    expect(html).toContain(locale === "kk" ? "бастапқы түсіндірмесі" : "Исходное объяснение");
    expect(html).toContain("Исходный серверный текст");
  });
  it("renders history dates in day.month.year order and escapes user comments", () => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(FindingHistory, { finding: { ...finding, events: [{ seq: 1, event_type: "status_changed", from_status: "open", to_status: "confirmed", actor: "local", comment: "<script>user data</script>", created_at: finding.created_at }] } })));
    expect(html).toContain("04.11.2026 17:34"); expect(html.replace(/<[^>]*>/g, "")).not.toContain("2026-11-04"); expect(html).not.toContain("<script>");
  });
});
