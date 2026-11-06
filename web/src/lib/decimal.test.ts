import { describe, expect, it } from "vitest";
import { formatAmount, formatDecimal, formatFieldValue } from "./decimal";
describe("exact RU decimal formatting", () => {
  it.each([
    ["1153600.000000", "1\u00a0153\u00a0600,00"],
    ["9007199254740993.00000100", "9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,000001"],
    ["12", "12,00"], ["1.2000", "1,20"], ["invalid", "invalid"],
  ])("formats amount %s without rounding significant digits", (input, expected) => expect(formatAmount(input)).toBe(expected));
  it.each([
    ["1000000.00", "1\u00a0000\u00a0000,00"],
    ["-1234.0500", "-1\u00a0234,0500"],
    [
      "900719925474099312345.01",
      "900\u00a0719\u00a0925\u00a0474\u00a0099\u00a0312\u00a0345,01",
    ],
    ["0.00", "0,00"],
    ["12", "12"],
  ])("formats %s exactly", (input, expected) =>
    expect(formatDecimal(input)).toBe(expected),
  );
  it("shows missing values and preserves text", () => {
    expect(formatFieldValue(null, "decimal")).toBe("Не найдено");
    expect(formatFieldValue("DEMO-001", "string")).toBe("DEMO-001");
  });
});
