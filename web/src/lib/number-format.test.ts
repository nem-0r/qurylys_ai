import { describe, expect, it } from "vitest";
import { formatNumber } from "./number-format";

describe("shared RU/KK number presentation", () => {
  it.each([[10283, "10\u00a0283"], [7229, "7\u00a0229"], [1000000, "1\u00a0000\u00a0000"], [0, "0"], [-10283.5, "-10\u00a0283,5"]] as const)("formats %s as %s", (value, expected) => {
    expect(formatNumber(value)).toBe(expected);
  });
  it("rounds elapsed seconds for display while retaining comma and grouping", () => {
    expect(formatNumber(10283.56, { maximumFractionDigits: 1 })).toBe("10\u00a0283,6");
  });
  it.each([undefined, NaN, Infinity])("keeps missing/nonfinite values explicit: %s", (value) => {
    expect(formatNumber(value)).toBe("—");
  });
});
