// @vitest-environment jsdom
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { line, pages } from "@/lib/boq-test-fixture";
import { BoqLineCard, BoqLines } from "./boq-lines";

const render = (overrides = {}) => renderToStaticMarkup(createElement(BoqLineCard, { line: { ...line, ...overrides }, pages, onSource: () => {} }));
describe("BoQ snapshot presentation", () => {
  it("preserves exact decimal strings, raw text, nulls, Cyrillic and escaped document content", () => {
    const html = render();
    expect(html).toContain("9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,0100");
    expect(html).toContain("0,00000001");
    expect(html).toContain("Не извлечено");
    expect(html).toContain("9 007 199 254 740 993,0100");
    expect(html).toContain("Құрылыс");
    expect(html).not.toContain("<script>");
    expect(html).toContain("Не удалось разобрать число: Стоимость строки");
    expect(html).toContain("м3");
    expect(html).toContain("куб.м");
    expect(html).not.toContain("Подтвердить");
  });
  it("labels row position separately from printed item code and offers cell-specific source actions", () => {
    const html = render();
    expect(html).toContain("Строка 1 · Позиция");
    expect(html).toContain("Позиция: 01");
    expect(html).toContain('aria-label="Показать источник: Количество, строка 1, страница 2"');
    expect(html).toContain('aria-label="Показать источник: Вся строка, строка 1, страница 1"');
    expect(html).toContain("<details");
  });
  it.each([["section", "Раздел"], ["subtotal", "Промежуточный итог"], ["total", "Итого"], ["vat", "НДС"], ["total_with_vat", "Итого с НДС"], ["future_kind", "Тип не определён"]])("keeps %s rows instead of filtering them out", (row_kind, label) => {
    expect(render({ row_kind, quantity: "0", line_total: "0.00" })).toContain(label);
    expect(render({ row_kind, line_total: "0.00" })).toContain("0,00");
  });
  it("distinguishes no extraction from a completed extraction without rows", () => {
    const pending = renderToStaticMarkup(createElement(BoqLines, { data: { extraction_run_id: null, lines: [] }, onSource: () => {} }));
    const empty = renderToStaticMarkup(createElement(BoqLines, { data: { extraction_run_id: "run", lines: [] }, onSource: () => {} }));
    expect(pending).toContain("ещё не выполнено");
    expect(empty).toContain("строки сметы не найдены");
    expect(empty).not.toContain("ещё не выполнено");
  });
});


import { LocalePreview } from "./i18n-provider";
import { dictionaries } from "@/lib/locale-store";

describe.each(["ru", "kk"] as const)("%s numeric cell coverage", (locale) => {
  it("localizes unavailable numeric reasons next to the affected cell and preserves raw evidence", () => {
    const t = dictionaries[locale];
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(BoqLineCard, {
      line: { ...line, quantity: null, unit_price: null, quantity_raw: "123456789012345678901234567890", parse_flags: ["numeric_out_of_range", "numeric_out_of_range:quantity", "multi_value_cell", "multi_value_cell:unit_price", "future_flag"] },
      pages, onSource: () => {},
    })));
    const host = new DOMParser().parseFromString(html, "text/html");
    const cells = host.querySelectorAll(".boq-values dd");
    expect(cells[1].textContent).toContain(t.boq.flagLabels.numeric_out_of_range);
    expect(cells[2].textContent).toContain(t.boq.flagLabels.multi_value_cell);
    expect(cells[3].textContent).not.toContain(t.boq.flagLabels.multi_value_cell);
    expect(html).toContain("123456789012345678901234567890");
    expect(html).toContain(`${t.boq.unknownFlag}: future_flag`);
    expect(html).not.toContain(t.ui.unknownReason);
    expect(html).not.toContain("numeric_out_of_range");
  });
  it("renders prefixed, unknown and metadata flags without undefined reasons", () => {
    const t = dictionaries[locale];
    const flags = ["unparseable:line_total", "numeric_scale_rounded:quantity", "table_schema:item", "column_confidence:0.46", "code_is_row_number", "foo_bar", "missing_code"];
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(BoqLineCard, { line: { ...line, parse_flags: flags }, pages, onSource: () => {} })));
    const host = new DOMParser().parseFromString(html, "text/html");
    const text = host.body.textContent ?? "";
    expect(text).toContain(`${t.boq.unparseable}: ${t.boq.line_total}`);
    expect(text).toContain(`${t.boq.flagLabels.numeric_scale_rounded}: ${t.boq.quantity}`);
    expect(text).toContain(t.boq.flagLabels.code_is_row_number);
    expect(text).toContain(`${t.boq.unknownFlag}: foo_bar`);
    expect(text).toContain(`${t.boq.schemaLine}: ${t.boq.schemaKinds.item} · ${t.boq.columnConfidence} 46%`);
    expect(text).not.toContain(t.ui.unknownReason);
    expect(text).not.toContain("column_confidence");
    expect(text).not.toContain("table_schema");
    expect(host.querySelector(".boq-schema-warning")).not.toBeNull();
    const list = host.querySelector(".boq-flags")?.textContent ?? "";
    expect(list).not.toContain(t.boq.schemaLine);
    expect(list).not.toContain("foo_bar");
  });
  it("uses a neutral style for confident schemas", () => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(BoqLineCard, { line: { ...line, parse_flags: ["table_schema:resource", "column_confidence:0.90"] }, pages, onSource: () => {} })));
    expect(html).not.toContain("boq-schema-warning");
    expect(html).toContain("90%");
    expect(html).not.toContain('class="boq-flags"');
  });
});
