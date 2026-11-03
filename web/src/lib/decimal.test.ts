import { describe, expect, it } from "vitest";
import { formatDecimal, formatFieldValue } from "./decimal";
describe("exact RU decimal formatting", () => {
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
