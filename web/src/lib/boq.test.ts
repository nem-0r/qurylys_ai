import { describe, expect, it } from "vitest";
import { boqFlagLabel, boqSources } from "./boq";

import { line, pages } from "./boq-test-fixture";

describe("BoQ source geometry", () => {
  it("uses each cell's page and its real dimensions, without rotating twice", () => {
    const sources = boqSources(line, pages);
    expect(sources[0].evidence?.bbox).toEqual(line.row_bbox);
    expect(sources.find((s) => s.key === "cell:quantity")?.evidence).toEqual({ page: 2, bbox: [50, 50, 100, 70], pageWidth: 800, pageHeight: 600 });
  });
  it("never borrows the row dimensions for another page", () => {
    const sources = boqSources(line);
    expect(sources[0].evidence?.pageWidth).toBe(600);
    expect(sources.find((s) => s.key === "cell:quantity")).toEqual({ key: "cell:quantity", label: "Количество", page: 2 });
  });
  it.each([[0, 0, NaN, 40], [0, 0, 700, 30], [30, 20, 10, 40], [10, 20, 10, 40], [1, 2, 3], []].map((bbox) => ({ bbox })))("keeps page navigation but rejects invalid overlay $bbox", ({ bbox }) => {
    expect(boqSources({ ...line, row_bbox: bbox })[0].evidence).toBeUndefined();
  });
  it("keeps null-coordinate cells navigable and omits invalid page numbers", () => {
    const sources = boqSources({ ...line, page_no: 0, cells: { unit: { text: "м3", page_no: 1, bbox: null } } }, pages);
    expect(sources).toEqual([{ key: "cell:unit", label: "Единица", page: 1 }]);
  });
  it("translates flags and labels unknown backend flags", () => {
    expect(boqFlagLabel("continuation_merged")).toContain("объединено");
    expect(boqFlagLabel("ambiguous:quantity")).toBe("Неоднозначное число: Количество");
    expect(boqFlagLabel("future_flag")).toBe("Неизвестный признак: future_flag");
  });
});
