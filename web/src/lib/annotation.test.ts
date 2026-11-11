import { describe, expect, it, vi } from "vitest";
import type { LabelOut } from "@/lib/api/annotation-types";
import {
  cellsFromLabels, formatInterval, formatKappa, formatPercent, groupOrder, labelsFromCells, lineKeysOf,
  loadAnnotatorName, missingToKey, missingUnits, nextLineKey, NO_LINES, pointsEvidence, saveAnnotatorName, unitKey,
} from "./annotation";
import { parseMarkdown } from "./markdown-lite";
import { annotationCopy } from "./annotation-copy";

const label = (field: string, flag: LabelOut["flag"], raw: string | null, lineKey = ""): LabelOut => ({
  id: field, document_id: "d", annotator: "Aida", role: "A", field_name: field, line_key: lineKey, flag, raw_value: raw,
  canonical_value: raw, evidence: null, mode: "blind", guideline_version: "ag-1", rationale: null, comment: null, supersedes_id: null,
  submitted: false, created_at: "2026-01-01T00:00:00Z",
});

describe("label state", () => {
  it("never sends empty value cells and never invents not_present", () => {
    const labels = labelsFromCells({
      [unitKey("customer")]: { flag: "value", raw: "   " },
      [unitKey("contractor")]: { flag: "value", raw: " ТОО «Пример» " },
      [unitKey("currency")]: { flag: "not_present", raw: "ignored" },
    });
    expect(labels).toEqual([
      { field_name: "contractor", line_key: "", flag: "value", raw_value: "ТОО «Пример»", evidence: null, comment: null },
      { field_name: "currency", line_key: "", flag: "not_present", raw_value: null, evidence: null, comment: null },
    ]);
  });
  it("round-trips saved labels", () => {
    const cells = cellsFromLabels([label("customer", "value", "A"), label("currency", "ambiguous", null)]);
    expect(cells[unitKey("customer")]).toEqual({ flag: "value", raw: "A" });
    expect(cells[unitKey("currency")].flag).toBe("ambiguous");
  });
  it("lists contract gaps and per-line BoQ gaps in the server format", () => {
    const cells = { [unitKey("contract_number")]: { flag: "value" as const, raw: "12" } };
    expect(missingUnits("contract_v1", cells)).toHaveLength(6);
    expect(missingUnits("boq_v1", {})).toEqual([NO_LINES]);
    const gaps = missingUnits("boq_v1", { [unitKey("row_kind", "p2:r1")]: { flag: "value", raw: "item" } }, ["p2:r1"]);
    expect(gaps).toContain("unit/p2:r1");
    expect(gaps).not.toContain("row_kind/p2:r1");
    expect(missingToKey("unit/p2:r1")).toBe("unit|p2:r1");
    expect(missingToKey("contract_date")).toBe("contract_date|");
    expect(missingToKey(NO_LINES)).toBeNull();
  });
  it("orders line keys numerically and allocates the next row on a page", () => {
    const cells = { [unitKey("unit", "p10:r1")]: { flag: "value" as const, raw: "" }, [unitKey("unit", "p2:r11")]: { flag: "value" as const, raw: "" }, [unitKey("unit", "p2:r2")]: { flag: "value" as const, raw: "" } };
    expect(lineKeysOf(cells)).toEqual(["p2:r2", "p2:r11", "p10:r1"]);
    expect(nextLineKey(lineKeysOf(cells), 2)).toBe("p2:r12");
    expect(nextLineKey([], 3)).toBe("p3:r1");
  });
  it("builds API evidence only from a proper rectangle", () => {
    expect(pointsEvidence(2)).toEqual({ page_no: 2 });
    expect(pointsEvidence(2, [10.04, 20, 30, 40.06], " x ")).toEqual({ page_no: 2, bbox: [10, 20, 30, 40.1], text: "x" });
    expect(pointsEvidence(2, [30, 20, 10, 40])).toEqual({ page_no: 2 });
  });
});

describe("annotator name memory", () => {
  it("survives storage that throws", () => {
    const broken = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("denied"); } };
    vi.stubGlobal("localStorage", broken);
    expect(loadAnnotatorName()).toBe("");
    expect(() => saveAnnotatorName("Aida")).not.toThrow();
    vi.unstubAllGlobals();
  });
});

describe("metric formatting", () => {
  it("uses NBSP, decimal comma and percent", () => {
    expect(formatPercent(0.8333)).toBe("83,3 %");
    expect(formatPercent(1)).toBe("100,0 %");
    expect(formatPercent(null)).toBe("—");
    expect(formatInterval([0.5, 0.9125])).toBe("50,0 % – 91,3 %");
    expect(formatInterval(null)).toBe("—");
    expect(formatKappa(0.6)).toBe("0,60");
    expect(formatKappa(null)).toBe("—");
  });
  it("sorts rule before rule+llm", () => {
    expect(groupOrder(["rule+llm", "x", "rule"])).toEqual(["rule", "rule+llm", "x"]);
  });
});

describe("copy and markdown", () => {
  it("has the same keys and different text for RU and KK", () => {
    const ru = annotationCopy("ru"), kk = annotationCopy("kk");
    expect(Object.keys(kk)).toEqual(Object.keys(ru));
    expect(ru.notPresent).toContain("Нет в документе");
    expect(kk.submit).not.toBe(ru.submit);
    for (const [key, value] of Object.entries(kk)) expect(value, key).not.toBe("");
  });
  it("parses headings, tables, lists and inline code without HTML", () => {
    const blocks = parseMarkdown("# T\n\n| a | b |\n|---|---|\n| `x` | **y** |\n\n- one\n- two\n\n1. s\n\n---\n<script>x</script>");
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "table", "list", "list", "rule", "paragraph"]);
    const table = blocks[1];
    expect(table.kind === "table" && table.rows[0][0][0]).toEqual({ text: "x", code: true });
    const last = blocks[5];
    expect(last.kind === "paragraph" && last.inline[0].text).toBe("<script>x</script>");
  });
});

import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { isSmallN, languageBucket, languageOrder, SMALL_N } from "./annotation";
import { languageLabel } from "./annotation-copy";
import { LanguageBreakdown } from "@/components/annotation-metrics";
import type { FieldMetrics, GroupMetrics, ScoreResult } from "@/lib/api/annotation-types";

describe("language breakdown helpers", () => {
  it("orders buckets ru, kk, mixed, und and normalises Document.language", () => {
    expect(languageOrder(["und", "mixed", "kk", "ru", "zz"])).toEqual(["ru", "kk", "mixed", "und", "zz"]);
    expect(languageBucket("unknown")).toBe("und");
    expect(languageBucket(undefined)).toBe("und");
    expect(languageBucket("mixed")).toBe("mixed");
  });
  it("flags fewer than 10 units as small", () => {
    expect(SMALL_N).toBe(10);
    expect(isSmallN(9)).toBe(true);
    expect(isSmallN(10)).toBe(false);
  });
  it("has RU and KK copy for every bucket", () => {
    const ru = annotationCopy("ru");
    const kk = annotationCopy("kk");
    expect(languageLabel(ru, "mixed")).toBe("RU+KK");
    expect(languageLabel(kk, "und")).toBe("анықталмаған");
    expect(ru.colLanguage).toBe("Язык");
    expect(kk.colLanguage).toBe("Тілі");
    expect(kk.langSmallN).toBe("деректер аз");
    expect(ru.langSmallN).toBe("мало данных");
    expect(ru.langTitle).toBe("По языку / Тіл бойынша");
  });
});

const metrics = (n: number): FieldMetrics => ({
  n, tp: n, fp: 0, fp_wrong: 0, fp_spurious: 0, fn: 0, tn: 0, precision: 1, recall: 1, f1: 1, accuracy: 1,
  ci95: { precision: null, recall: null, accuracy: null }, excluded_ambiguous: 0, disputed: 0, pending: 0,
});
const group = (docs: number, n: number): GroupMetrics => ({ docs, fields: { customer: metrics(n) } });
const result: ScoreResult = {
  schema: "contract_v1", mode: "blind", assisted_biased: false, gold_complete: true, docs_total: 3, docs_scored: 3,
  docs_without_extraction: 0, docs_filtered_out: 0, groups: { rule: group(3, 3) }, warnings: [],
  by_document_language: { rule: { kk: group(1, 1), ru: group(12, 12) } },
  by_evidence_language: { rule: { ru: group(2, 2), und: group(1, 1) } },
  evidence_language: { rule: {}, units: { ru: 2, kk: 0, und: 1 }, unavailable_documents: 0 },
};

describe("LanguageBreakdown rendering", () => {
  it("renders document-language tables in order with small-n warnings only below 10", () => {
    const html = renderToStaticMarkup(createElement(LanguageBreakdown, { result, copy: annotationCopy("ru") }));
    expect(html).toContain("По языку / Тіл бойынша");
    expect(html.indexOf("rule:ru")).toBeGreaterThan(-1);
    expect(html.indexOf("data-group=\"rule:ru\"")).toBeLessThan(html.indexOf("data-group=\"rule:kk\""));
    expect((html.match(/data-small-n/g) ?? []).length).toBe(1); // kk (n=1); ru has n=12
    expect(html).toContain("мало данных");
    expect(html).toContain('value="document"');
  });
  it("renders KK copy and tolerates old runs without breakdown keys", () => {
    const old = { ...result, by_document_language: undefined, by_evidence_language: undefined, evidence_language: undefined };
    const html = renderToStaticMarkup(createElement(LanguageBreakdown, { result: old, copy: annotationCopy("kk") }));
    expect(html).toContain("Тіл бойынша / По языку");
    expect(html).toContain("Бұл есептеу үшін тіл бойынша деректер жоқ.");
  });
});

describe(".ident typography", () => {
  const css = readFileSync(new URL("../app/globals.css", import.meta.url), "utf8");
  const block = /\.ident\s*\{([^}]*)\}/.exec(css)?.[1] ?? "";
  it("turns off every feature that can restyle an ASCII hyphen", () => {
    expect(block).toMatch(/font-variant-numeric:\s*normal/);
    expect(block).toMatch(/font-variant-ligatures:\s*none/);
    for (const tag of ["tnum", "case", "calt", "liga", "dlig", "zero", "ss01"]) {
      expect(block).toContain(`"${tag}" 0`);
    }
    expect(block).toMatch(/hyphens:\s*none/);
  });
  it("is declared after the code/tabular-nums rule so it wins at equal-or-higher specificity", () => {
    expect(css.indexOf(".ident {")).toBeGreaterThan(css.indexOf("code,\npre,\n.tabular-nums"));
  });
});
