import type { Dictionary } from "./i18n";
import { ru } from "./i18n";
import { kk } from "./kk";

export type Locale = "ru" | "kk";
export const LOCALE_KEY = "qurylys-locale";
const EVENT = "qurylys-locale-change";
export const dictionaries: Record<Locale, Dictionary> = { ru, kk };
export const intlLocales: Record<Locale, string> = { ru: "ru-RU", kk: "kk-KZ" };
export function parseLocale(value: unknown): Locale {
  return value === "kk" ? "kk" : "ru";
}
export function getLocale(): Locale {
  return typeof document === "undefined" ? "ru" : parseLocale(document.documentElement.lang);
}
export function setLocale(locale: Locale) {
  document.documentElement.lang = locale;
  try { localStorage.setItem(LOCALE_KEY, locale); } catch { /* In-memory switching still works. */ }
  window.dispatchEvent(new Event(EVENT));
}
export function subscribeLocale(listener: () => void) {
  const onStorage = (event: StorageEvent) => {
    if (event.key !== LOCALE_KEY && event.key !== null) return;
    document.documentElement.lang = parseLocale(event.key === null ? null : event.newValue);
    listener();
  };
  window.addEventListener(EVENT, listener);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(EVENT, listener);
    window.removeEventListener("storage", onStorage);
  };
}
// The first hydrated render uses Russian, matching server HTML. The external
// store then reads the language restored before paint without remounting forms.
export const localeScript = `try{document.documentElement.lang=localStorage.getItem('${LOCALE_KEY}')==='kk'?'kk':'ru'}catch{}`;
