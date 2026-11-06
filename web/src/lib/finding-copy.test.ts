import { describe, expect, it } from "vitest";
import { findingCopy, findingDate, findingVariantLabel } from "./finding-copy";
const rules = ["boq.unparseable_number", "boq.number_ambiguous", "boq.missing_value", "boq.line_arithmetic", "boq.nonpositive", "boq.unknown_unit", "boq.duplicate_code", "boq.no_lines", "boq.total_missing", "boq.sum_skipped", "boq.sum_total", "boq.subtotal", "boq.vat_total", "boq.vat_rate", "contract.number_homoglyph", "llm.unlocated", "rule_error", "compare.selection", "compare.contract_boq_total"];
describe.each(["ru", "kk"] as const)("%s deterministic finding copy", (locale) => {
  it.each(rules)("maps known backend rule %s.v1", (rule) => {
    const copy = findingCopy({ rule_id: `${rule}.v1`, explanation: "Raw source" }, locale);
    expect(copy.known).toBe(true); expect(copy.text).not.toContain("Raw source"); expect(copy.text).not.toContain("undefined");
  });
  it("keeps future rule versions explicitly as original source", () => {
    const copy = findingCopy({ rule_id: "boq.line_arithmetic.v2", explanation: "Unknown explanation" }, locale);
    expect(copy.known).toBe(false); expect(copy.text).toBe("Unknown explanation");
    expect(copy.sourceLabel).toContain(locale === "kk" ? "бастапқы" : "Исходное");
  });
  it("formats only supplied decimals exactly, never computes or rounds them", () => {
    const copy = findingCopy({ rule_id: "boq.line_arithmetic.v1", explanation: "source", details: { quantity: "2.500", computed: "9007199254740993.000000001", difference: "-0.010000", tolerance: "not a decimal" } }, locale);
    expect(copy.facts.join(" ")).toContain("2,500");
    expect(copy.facts.join(" ")).toContain("9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,000000001");
    expect(copy.facts.join(" ")).toContain("-0,01");
    expect(copy.facts.join(" ")).not.toContain("not a decimal");
  });
  it("distinguishes missing comparison, consistent comparison, and uncertain VAT", () => {
    const base = { rule_id: "compare.contract_boq_total.v1", explanation: "source" };
    expect(findingCopy({ ...base, details: { missing: "не извлечена сумма договора" } }, locale).text).toContain(locale === "kk" ? "өткізілмеді" : "пропущено");
    expect(findingCopy({ ...base, category: "document_inconsistency" }, locale).text).toContain(locale === "kk" ? "сәйкес" : "согласуется");
    expect(findingCopy({ ...base, details: { vat_rate_certain: false } }, locale).text).toContain(locale === "kk" ? "белгісіз" : "не определена однозначно");
  });
  it("renders VAT variants without the contradictory nested label", () => {
    const label = findingVariantLabel("итог ведомости с НДС без НДС 12%", locale);
    expect(label).toContain("12%");
    expect(label).toContain(locale === "kk" ? "алынып тасталған" : "за вычетом");
    expect(label).not.toContain("с НДС без НДС");
    expect(findingVariantLabel("unknown label", locale)).toBeNull();
  });
});
it("formats history date explicitly as dd.mm.yyyy with time", () => {
  expect(findingDate("2026-11-04T12:34:56Z")).toBe("04.11.2026 17:34");
  expect(findingDate("invalid")).toBe("—");
});

describe.each(["ru", "kk"] as const)("%s precision-aware findings", (locale) => {
  it("shows exact tolerance components and an unconfirmed scale hint without rescaling", () => {
    const copy = findingCopy({ rule_id: "boq.line_arithmetic.v1", explanation: "server", details: {
      computed: "1234.56", stated: "1.23456", tolerance_parts: { configured: "0.01", total_rounding: "0.5", unit_price_rounding: "0.00001", quantity_rounding: "9007199254740993.01" },
      scale_hint: "total_in_thousands", scale_evidence: false,
    } }, locale);
    expect(copy.facts.join(" ")).toContain("9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,01");
    expect(copy.facts.join(" ")).toContain("0,00001");
    expect(copy.facts.join(" ")).toContain(locale === "kk" ? "құжатта растау жоқ" : "подтверждения в документе нет");
    expect(copy.text).toContain(locale === "kk" ? "сәйкес келмейді" : "не совпадает");
  });
  it("distinguishes an evidence-backed scale reading from an arithmetic error", () => {
    const copy = findingCopy({ rule_id: "boq.line_arithmetic.v1", explanation: "server", category: "requires_review", details: { scale_reading: "price_in_thousands", scale_factor: 1000 } }, locale);
    expect(copy.text).toContain(locale === "kk" ? "қолмен тексеру" : "ручная проверка");
    expect(copy.facts.join(" ")).toContain(locale === "kk" ? "Мәндер өзгертілмеді" : "Значения не изменены");
  });
});
