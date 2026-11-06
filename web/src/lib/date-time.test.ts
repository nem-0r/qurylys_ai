import { describe, expect, it } from "vitest";
import { formatCalendarDate, formatDisplayDate, formatDisplayDateTime } from "./date-time";

describe.each(["ru", "kk"] as const)("%s date presentation", (locale) => {
  it("uses dd.mm.yyyy for calendar dates and handles invalid/missing data", () => {
    expect(formatDisplayDate("2026-11-06", locale)).toBe("06.11.2026");
    expect(formatDisplayDateTime("2026-11-06", locale)).toBe("06.11.2026");
    expect(formatCalendarDate("2024-02-29", locale)).toBe("29.02.2024");
    for (const value of [null, undefined, "", "invalid", "2026-02-29", "2026-02-30T00:00:00Z"])
      expect(formatDisplayDate(value, locale)).toBe("—");
  });
  it("uses Almaty time including date/year rollover, offsets and naive API UTC", () => {
    expect(formatDisplayDateTime("2026-11-06T00:04:59Z", locale)).toBe("06.11.2026 05:04");
    expect(formatDisplayDateTime("2026-11-06T19:04:00Z", locale)).toBe("07.11.2026 00:04");
    expect(formatDisplayDateTime("2026-12-31T23:59:00Z", locale)).toBe("01.01.2027 04:59");
    expect(formatDisplayDateTime("2026-11-06T05:04:00+05:00", locale)).toBe("06.11.2026 05:04");
    expect(formatDisplayDateTime("2026-11-06T00:04:00", locale)).toBe("06.11.2026 05:04");
    expect(formatDisplayDate("2026-11-06T19:04:00Z", locale)).toBe("07.11.2026");
  });
});
