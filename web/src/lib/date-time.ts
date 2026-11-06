import { intlLocales, type Locale } from "./locale-store";

export const DISPLAY_TIME_ZONE = "Asia/Almaty";

/** Calendar dates retain their day; timestamps are instants displayed in Almaty. */
export function formatCalendarDate(value: string, locale: Locale = "ru"): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(`${value}T00:00:00Z`);
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== value) return null;
  return formatParts(date, locale, false, "UTC");
}

function formatParts(date: Date, locale: Locale, withTime: boolean, timeZone = DISPLAY_TIME_ZONE): string {
  const parts = new Intl.DateTimeFormat(intlLocales[locale], {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    ...(withTime ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23" as const } : {}),
  }).formatToParts(date);
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)!.value;
  // Intl's kk-KZ ordering is ISO; both supported UIs require dd.mm.yyyy.
  const day = `${part("day")}.${part("month")}.${part("year").padStart(4, "0")}`;
  return withTime ? `${day} ${part("hour")}:${part("minute")}` : day;
}

export function formatDisplayDate(value: string | null | undefined, locale: Locale = "ru", withTime = false): string {
  if (!value) return "—";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return formatCalendarDate(value, locale) ?? "—";
  // The API also supplies naive ISO timestamps representing UTC, never browser local time.
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value) || !formatCalendarDate(value.slice(0, 10), locale)) return "—";
  const date = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`);
  return Number.isFinite(date.getTime()) ? formatParts(date, locale, withTime) : "—";
}

export function formatDisplayDateTime(value: string, locale: Locale = "ru"): string {
  return formatDisplayDate(value, locale, true);
}
