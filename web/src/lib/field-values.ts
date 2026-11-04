import { formatDecimal } from "./decimal";
import { dictionaries, type Locale } from "./locale-store";

export const durationUnits = {
  calendar_day: ["календарный день", "календарных дня", "календарных дней"],
  working_day: ["рабочий день", "рабочих дня", "рабочих дней"],
  month: ["месяц", "месяца", "месяцев"],
  year: ["год", "года", "лет"],
} as const;
export type DurationUnit = keyof typeof durationUnits;
export type Deadline =
  | { kind: "duration"; amount: number; unit: DurationUnit }
  | { kind: "date"; date: string };
export type Party = { legal_form: string; name: string };

export function parseObject(value: string | null): Record<string, unknown> | null {
  if (value === null) return null;
  try {
    const parsed: unknown = JSON.parse(value);
    return parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

export function formatDate(value: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  const date = new Date(`${value}T00:00:00Z`);
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== value)
    return null;
  return `${match[3]}.${match[2]}.${match[1]}`;
}

export function parseDeadline(value: string | null): Deadline | null {
  const obj = parseObject(value);
  if (obj?.kind === "date" && typeof obj.date === "string" && formatDate(obj.date))
    return { kind: "date", date: obj.date };
  if (
    obj?.kind === "duration" && typeof obj.amount === "number" &&
    Number.isSafeInteger(obj.amount) && obj.amount >= 0 &&
    typeof obj.unit === "string" && Object.hasOwn(durationUnits, obj.unit)
  ) return { kind: "duration", amount: obj.amount, unit: obj.unit as DurationUnit };
  return null;
}

export function parseParty(value: string | null): Party | null {
  const obj = parseObject(value);
  return obj && typeof obj.legal_form === "string" && obj.legal_form.trim() &&
    typeof obj.name === "string" && obj.name.trim()
    ? { legal_form: obj.legal_form.trim(), name: obj.name.trim() }
    : null;
}

const kazakhDurationUnits: Record<DurationUnit, string> = {
  calendar_day: "күнтізбелік күн", working_day: "жұмыс күні", month: "ай", year: "жыл",
};
export function durationUnitLabel(unit: DurationUnit, locale: Locale = "ru"): string {
  return locale === "kk" ? kazakhDurationUnits[unit] : durationUnits[unit][2];
}
export function formatDuration(amount: number, unit: DurationUnit, locale: Locale = "ru"): string {
  if (locale === "kk") return `${amount} ${kazakhDurationUnits[unit]}`;
  const n = Math.abs(amount);
  const form = n % 100 >= 11 && n % 100 <= 14 ? 2 : n % 10 === 1 ? 0 :
    n % 10 >= 2 && n % 10 <= 4 ? 1 : 2;
  return `${amount} ${durationUnits[unit][form]}`;
}

export interface FieldDisplay { text: string; raw: boolean; title?: string }
export function displayFieldValue(value: string | null, type: string, locale: Locale = "ru"): FieldDisplay {
  if (value === null) return { text: dictionaries[locale].ui.notFound, raw: false };
  const fallback = { text: value, raw: true };
  if (type === "deadline") {
    const deadline = parseDeadline(value);
    if (!deadline) return fallback;
    return deadline.kind === "duration"
      ? { text: formatDuration(deadline.amount, deadline.unit, locale), raw: false }
      : { text: formatDate(deadline.date)!, title: deadline.date, raw: false };
  }
  if (type === "party") {
    const party = parseParty(value);
    return party ? { text: `${party.legal_form} «${party.name}»`, raw: false } : fallback;
  }
  if (type === "date") {
    const date = formatDate(value);
    return date ? { text: date, title: value, raw: false } : fallback;
  }
  if (type === "decimal") return { text: formatDecimal(value), raw: false };
  if (["string", "text", "currency", "number"].includes(type))
    return { text: value, raw: false };
  return fallback;
}
