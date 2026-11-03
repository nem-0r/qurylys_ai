import { describe, expect, it } from "vitest";
import { displayFieldValue, formatDuration, parseDeadline, parseParty, type DurationUnit } from "./field-values";

describe("Russian field values", () => {
  const cases: [DurationUnit, string[]][] = [
    ["calendar_day", ["календарный день", "календарных дня", "календарных дней"]],
    ["working_day", ["рабочий день", "рабочих дня", "рабочих дней"]],
    ["month", ["месяц", "месяца", "месяцев"]],
    ["year", ["год", "года", "лет"]],
  ];
  for (const [unit, forms] of cases) {
    it.each([0, 1, 2, 3, 4, 5, 11, 12, 13, 14, 21, 22, 25, 90, 101, 111, 112])(`declines ${unit}: %i`, (amount) => {
      const index = [1, 21, 101].includes(amount) ? 0 : [2, 3, 4, 22].includes(amount) ? 1 : 2;
      expect(formatDuration(amount, unit)).toBe(`${amount} ${forms[index]}`);
    });
  }
  it("formats the extracted deadline JSON", () => {
    expect(displayFieldValue('{"amount":90,"kind":"duration","unit":"calendar_day"}', "deadline"))
      .toEqual({ text: "90 календарных дней", raw: false });
  });
  it("formats parties", () => {
    expect(displayFieldValue('{"legal_form":"ЖШС","name":"Демо Құрылыс"}', "party"))
      .toEqual({ text: "ЖШС «Демо Құрылыс»", raw: false });
    expect(parseParty('{"legal_form":" ТОО ","name":" Компания "}'))
      .toEqual({ legal_form: "ТОО", name: "Компания" });
  });
  it("formats dates without timezone conversion and preserves ISO titles", () => {
    expect(displayFieldValue("2025-03-15", "date"))
      .toEqual({ text: "15.03.2025", title: "2025-03-15", raw: false });
    expect(displayFieldValue('{"kind":"date","date":"2024-02-29"}', "deadline"))
      .toEqual({ text: "29.02.2024", title: "2024-02-29", raw: false });
  });
  it.each(["not JSON", "null", "[]", "42", '"text"', "{}", '{"kind":"duration","amount":"90","unit":"month"}', '{"kind":"duration","amount":1,"unit":"toString"}', '{"kind":"duration","amount":1.5,"unit":"month"}', '{"kind":"duration","amount":-1,"unit":"year"}', '{"kind":"date","date":"2025-02-29"}', '{"legal_form":{},"name":"Acme"}', '{"legal_form":"ТОО","name":""}'])
    ("preserves unknown structures: %s", (value) => {
      for (const type of ["party", "deadline"]) {
        expect(displayFieldValue(value, type)).toEqual({ text: value, raw: true });
      }
    });
  it("handles missing values, invalid dates and unknown types", () => {
    expect(displayFieldValue(null, "deadline")).toEqual({ text: "Не найдено", raw: false });
    expect(parseDeadline(null)).toBeNull();
    expect(displayFieldValue("2025-02-30", "date")).toEqual({ text: "2025-02-30", raw: true });
    expect(displayFieldValue("opaque", "unknown")).toEqual({ text: "opaque", raw: true });
    expect(displayFieldValue("1234.00", "decimal").text).toBe("1\u00a0234,00");
    expect(displayFieldValue("Договор", "string").text).toBe("Договор");
  });
});
