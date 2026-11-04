import { runInNewContext } from "node:vm";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dictionaries, getLocale, intlLocales, LOCALE_KEY, localeScript, parseLocale, setLocale, subscribeLocale } from "./locale-store";
import { displayFieldValue, durationUnitLabel, formatDuration } from "./field-values";
import { warningText } from "./chat";
import { kk } from "./kk";
import { ru } from "./i18n";

afterEach(() => vi.unstubAllGlobals());
function environment(saved: unknown = "ru", blocked = false) {
  const root = { lang: "ru" };
  const window = new EventTarget();
  const storage = { getItem: vi.fn(() => { if (blocked) throw new Error("Storage blocked"); return saved; }), setItem: vi.fn(() => { if (blocked) throw new Error("Storage blocked"); }) };
  vi.stubGlobal("document", { documentElement: root });
  vi.stubGlobal("window", window);
  vi.stubGlobal("localStorage", storage);
  return { root, window, storage };
}
function storageEvent(key: string | null, newValue: string | null) {
  return Object.assign(new Event("storage"), { key, newValue });
}
function leaves(value: unknown, path = ""): Record<string, string> {
  if (typeof value === "string") return { [path]: value };
  return Object.assign({}, ...Object.entries(value as object).map(([key, child]) => leaves(child, `${path}.${key}`)));
}

describe("RU/KZ locale contract", () => {
  it("provides nonempty Kazakh copy for every Russian dictionary leaf", () => {
    const russian = leaves(ru), kazakh = leaves(kk);
    expect(Object.keys(kazakh).sort()).toEqual(Object.keys(russian).sort());
    Object.values(kazakh).forEach((text) => expect(text.trim()).not.toBe(""));
    expect(dictionaries.ru).toBe(ru); expect(dictionaries.kk).toBe(kk);
    expect(intlLocales).toEqual({ ru: "ru-RU", kk: "kk-KZ" });
  });
  it.each([null, undefined, "kz", "en", "KK", "", { locale: "kk" }])("defaults unsupported persisted value %j to Russian", (value) => {
    expect(parseLocale(value)).toBe("ru");
  });
  it("uses Russian for server rendering without browser globals", () => {
    expect(getLocale()).toBe("ru");
  });
  it.each(["kk", "ru", "kz", "</script><script>alert(1)</script>", null])("restores only a supported locale before hydration from %j", (saved) => {
    const { root, storage } = environment(saved);
    runInNewContext(localeScript, { document, localStorage: storage });
    expect(root.lang).toBe(saved === "kk" ? "kk" : "ru");
  });
  it("restores Russian safely when storage is unavailable", () => {
    const { root, storage } = environment("kk", true);
    expect(() => runInNewContext(localeScript, { document, localStorage: storage })).not.toThrow();
    expect(root.lang).toBe("ru");
  });
  it("updates document language, persistence and all same-tab subscribers", () => {
    const { root, storage } = environment();
    const first = vi.fn(), second = vi.fn();
    const offFirst = subscribeLocale(first), offSecond = subscribeLocale(second);
    try {
      setLocale("kk");
      expect(root.lang).toBe("kk"); expect(getLocale()).toBe("kk");
      expect(storage.setItem).toHaveBeenCalledWith(LOCALE_KEY, "kk");
      expect(first).toHaveBeenCalledOnce(); expect(second).toHaveBeenCalledOnce();
      offFirst(); setLocale("ru");
      expect(first).toHaveBeenCalledOnce(); expect(second).toHaveBeenCalledTimes(2);
    } finally { offFirst(); offSecond(); }
  });
  it("keeps switching usable when storage writes are blocked", () => {
    const { root } = environment("ru", true);
    const changed = vi.fn(), off = subscribeLocale(changed);
    try {
      expect(() => setLocale("kk")).not.toThrow();
      expect(root.lang).toBe("kk"); expect(changed).toHaveBeenCalledOnce();
    } finally { off(); }
  });
  it("synchronizes another tab and storage deletion without reacting to unrelated preferences", () => {
    const { root, window } = environment();
    const changed = vi.fn(), off = subscribeLocale(changed);
    try {
      window.dispatchEvent(storageEvent("qurylys-theme", "dark"));
      expect(changed).not.toHaveBeenCalled();
      window.dispatchEvent(storageEvent(LOCALE_KEY, "kk"));
      expect(root.lang).toBe("kk"); expect(changed).toHaveBeenCalledOnce();
      window.dispatchEvent(storageEvent(null, null));
      expect(root.lang).toBe("ru"); expect(changed).toHaveBeenCalledTimes(2);
      window.dispatchEvent(storageEvent(LOCALE_KEY, "kz"));
      expect(root.lang).toBe("ru");
    } finally { off(); }
  });
  it.each([0, 1, 2, 11, 21, 90])("uses Kazakh duration units at %i without Russian plural suffixes", (amount) => {
    expect(formatDuration(amount, "calendar_day", "kk")).toBe(`${amount} күнтізбелік күн`);
    expect(formatDuration(amount, "working_day", "kk")).toBe(`${amount} жұмыс күні`);
    expect(formatDuration(amount, "month", "kk")).toBe(`${amount} ай`);
    expect(formatDuration(amount, "year", "kk")).toBe(`${amount} жыл`);
  });
  it("localizes absence and duration labels while preserving exact amounts, dates and unknown shapes", () => {
    expect(displayFieldValue(null, "string", "kk").text).toBe("Табылмады");
    expect(durationUnitLabel("month", "kk")).toBe("ай");
    expect(displayFieldValue('{"kind":"duration","amount":90,"unit":"calendar_day"}', "deadline", "kk").text).toBe("90 күнтізбелік күн");
    for (const [value, type] of [["9007199254740993.000000001", "decimal"], ["2026-11-04", "date"], ['{"future":"shape"}', "deadline"], ["Синтетический текст <script>", "string"]]) {
      expect(displayFieldValue(value, type, "kk")).toEqual(displayFieldValue(value, type, "ru"));
    }
  });
  it("translates warning codes with safe fallback labels and preserves server detail", () => {
    expect(warningText("ungrounded_numbers:9007199254740993.01", kk)).toBe("Тексерілмеген сандар — дереккөздермен расталмаған: 9007199254740993.01");
    expect(warningText("document_contains_instruction_like_text", kk)).toContain("Құжатта модель");
    expect(warningText("future_code:raw:detail", kk)).toBe("Басқа ескерту: raw:detail");
  });
});
