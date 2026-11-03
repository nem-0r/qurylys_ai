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
  it.each([["section", "Раздел"], ["subtotal", "Промежуточный итог"], ["total", "Итого"], ["vat", "НДС"], ["total_with_vat", "Итого с НДС"], ["future_kind", "Тип строки: future_kind"]])("keeps %s rows instead of filtering them out", (row_kind, label) => {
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
