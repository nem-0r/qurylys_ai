"use client";
import { createContext, useContext, useSyncExternalStore } from "react";
import { dictionaries, getLocale, intlLocales, setLocale, subscribeLocale, type Locale } from "@/lib/locale-store";

const LocaleContext = createContext<Locale>("ru");
export function I18nProvider({ children }: { children: React.ReactNode }) {
  const locale = useSyncExternalStore(subscribeLocale, getLocale, () => "ru" as const);
  return <LocaleContext value={locale}>{children}</LocaleContext>;
}
/** Explicit locale for deterministic previews and component regression tests. */
export function LocalePreview({ locale, children }: { locale: Locale; children?: React.ReactNode }) {
  return <LocaleContext value={locale}>{children}</LocaleContext>;
}
export function useI18n() {
  const locale = useContext(LocaleContext);
  return { locale, t: dictionaries[locale], formatLocale: intlLocales[locale], setLocale };
}
