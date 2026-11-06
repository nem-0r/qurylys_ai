"use client";
import { formatDisplayDate } from "@/lib/date-time";
import { useI18n } from "./i18n-provider";

export function DisplayDate({ value, withTime = true }: { value: string; withTime?: boolean }) {
  const { locale } = useI18n();
  return <time dateTime={value} title={value}>{formatDisplayDate(value, locale, withTime)}</time>;
}
