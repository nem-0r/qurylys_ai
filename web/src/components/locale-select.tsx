"use client";
import { useId } from "react";
import { useI18n } from "./i18n-provider";
import { parseLocale } from "@/lib/locale-store";

export function LocaleSelect({ compact = false }: { compact?: boolean }) {
  const { locale, t, setLocale } = useI18n();
  const id = useId();
  return <label className={compact ? "locale-select inline-label" : "inline-label"} htmlFor={id}>
    <span className={compact ? "sr-only" : undefined}>{t.settings.locale}</span>
    <select id={id} aria-label={t.settings.locale} value={locale} onChange={(event) => setLocale(parseLocale(event.target.value))}>
      <option value="ru" lang="ru">Русский</option>
      <option value="kk" lang="kk">Қазақша</option>
    </select>
  </label>;
}
