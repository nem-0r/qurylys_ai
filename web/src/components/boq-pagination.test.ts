// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { BoqLinesResponse } from "@/lib/api/types";
import { line, pages } from "@/lib/boq-test-fixture";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { BoqLines } from "./boq-lines";

let root: Root, host: HTMLDivElement;
const onSource = vi.fn();
const snapshot = (count: number, run = "synthetic-run"): BoqLinesResponse => ({
  extraction_run_id: run,
  lines: Array.from({ length: count }, (_, i) => ({ ...line, id: `row-${i}`, row_index: i, description: `Synthetic row ${i}`, row_kind: i === count - 1 ? "total" : "item" })),
});
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
  onSource.mockReset();
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.unstubAllGlobals(); });
async function show(data: BoqLinesResponse, locale: Locale = "ru", activeId?: string) {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(BoqLines, { data, pages, activeId, onSource }))));
}
async function click(label: string, last = false) {
  const buttons = [...host.querySelectorAll("button")].filter((b) => b.textContent === label);
  await act(async () => buttons[last ? buttons.length - 1 : 0].click());
}
async function jump(value: string) {
  const form = host.querySelector("form")!;
  (form.elements.namedItem("boq-result-page") as HTMLInputElement).value = value;
  await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
}

describe.each(["ru", "kk"] as const)("%s large BoQ navigation", (locale) => {
  const t = dictionaries[locale];
  it("bounds a 2501-row snapshot and reaches its final total, retaining exact numbers and cross-page evidence", async () => {
    await show(snapshot(2501), locale);
    expect(host.querySelectorAll(".boq-line")).toHaveLength(100);
    expect(host.querySelector('[role="status"]')?.textContent).toContain("1–100");
    expect(host.querySelector('[role="group"]')?.getAttribute("aria-label")).toBe(t.boq.navigation);
    expect(host.textContent).not.toContain("Synthetic row 100");
    await jump("26");
    await show(snapshot(2501), locale, "row-2500");
    expect(host.querySelectorAll(".boq-line")).toHaveLength(1);
    expect(host.textContent).toContain("Synthetic row 2500");
    expect(host.textContent).toContain(t.boq.kinds.total);
    expect(host.textContent).toContain("9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,0100");
    expect(host.querySelector(".field-active")).not.toBeNull();
    expect(document.activeElement).toBe(host.querySelector('[role="region"]'));
    const source = host.querySelectorAll(".boq-sources button")[2] as HTMLButtonElement;
    await act(async () => source.click());
    expect(onSource).toHaveBeenCalledWith("row-2500", expect.objectContaining({ page: 2, evidence: expect.objectContaining({ pageWidth: 800, pageHeight: 600 }) }));
    expect([...host.querySelectorAll("button")].filter((b) => b.textContent === t.ui.nextPage).every((b) => b.disabled)).toBe(true);
  });
  it("opens the page containing a linked row and follows a different linked row", async () => {
    const data = snapshot(2501);
    await show(data, locale, "row-2500");
    expect(host.querySelectorAll(".boq-line")).toHaveLength(1);
    expect(host.querySelector(".field-active .boq-description")?.textContent).toBe("Synthetic row 2500");
    await show(data, locale, "row-150");
    expect(host.querySelector(".field-active .boq-description")?.textContent).toBe("Synthetic row 150");
    // Users can browse away; a cache refresh or locale change must not trap them.
    await click(t.ui.previousPage);
    await show({ ...data, lines: [...data.lines] }, locale === "ru" ? "kk" : "ru", "row-150");
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 0");
  });
  it("resolves a linked row after data arrives and tolerates unknown or removed IDs", async () => {
    await show(snapshot(0), locale, "row-200");
    await show(snapshot(205), locale, "row-200");
    expect(host.querySelector(".field-active .boq-description")?.textContent).toBe("Synthetic row 200");
    await show(snapshot(205), locale, "missing-row");
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 200");
    expect(host.querySelector(".field-active")).toBeNull();
    await show(snapshot(101), locale, "missing-row");
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 100");
  });
  it("traverses every row exactly once through either navigation control, with usable boundaries", async () => {
    await show(snapshot(205), locale);
    const seen: string[] = [];
    for (let page = 0; page < 3; page++) {
      seen.push(...[...host.querySelectorAll(".boq-description")].map((p) => p.textContent!));
      if (page < 2) await click(t.ui.nextPage, true);
    }
    expect(seen).toEqual(Array.from({ length: 205 }, (_, i) => `Synthetic row ${i}`));
    await click(t.ui.previousPage);
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 100");
    await jump("1");
    expect([...host.querySelectorAll("button")].filter((b) => b.textContent === t.ui.previousPage).every((b) => b.disabled)).toBe(true);
  });
  it("resets navigation on a new extraction and clamps when the same snapshot shrinks", async () => {
    await show(snapshot(205), locale); await jump("3");
    await show(snapshot(101), locale);
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 100");
    await show(snapshot(205, "new-synthetic-run"), locale);
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 0");
    expect(host.querySelector('[role="status"]')?.textContent).toContain("1–100");
  });
  it("keeps navigation after a locale change and rejects invalid direct page numbers", async () => {
    const data = snapshot(205);
    await show(data, locale); await jump("2");
    for (const invalid of ["0", "4", "1.5", ""]) await jump(invalid);
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 100");
    await show(data, locale === "ru" ? "kk" : "ru");
    expect(host.querySelector(".boq-description")?.textContent).toBe("Synthetic row 100");
  });
});

it.each([0, 1, 100])("keeps %i-row snapshots unpaginated and renders honest empty states", async (count) => {
  await show(snapshot(count));
  expect(host.querySelectorAll(".boq-line")).toHaveLength(count);
  expect(host.querySelector("form")).toBeNull();
  if (!count) expect(host.textContent).toContain(dictionaries.ru.boq.noRows);
});
