import { describe, expect, it } from "vitest";
import { correctionValue } from "./field-value-inputs";

describe("structured review submissions", () => {
  it.each([
    [{ structure: "party", legal_form: "ЖШС", party_name: " Демо Құрылыс " }, { legal_form: "ЖШС", name: "Демо Құрылыс" }],
    [{ structure: "duration", amount: "90", unit: "calendar_day" }, { kind: "duration", amount: 90, unit: "calendar_day" }],
    [{ structure: "date", date: "2025-03-15" }, { kind: "date", date: "2025-03-15" }],
  ])("encodes the backend JSON string for %j", (fields, expected) => {
    const data = new FormData();
    Object.entries(fields).forEach(([key, value]) => data.set(key, value));
    const result = correctionValue(data);
    expect(typeof result).toBe("string");
    expect(JSON.parse(result)).toEqual(expected);
  });
  it("preserves unknown structures verbatim", () => {
    const data = new FormData();
    data.set("value", ' {"future":"shape"} ');
    expect(correctionValue(data)).toBe('{"future":"shape"}');
  });
  it("keeps plain dates in ISO for backend date validation", () => {
    const data = new FormData();
    data.set("value", "2025-03-15");
    expect(correctionValue(data)).toBe("2025-03-15");
  });
});
