// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { researchAnalysisMock } from "@/lib/api/mocks/research-analysis";
import { dictionaries } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { ResearchAnalysisResults } from "./research-analysis";

let host: HTMLDivElement, root: Root;
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.unstubAllGlobals(); });
// Each stratum has a separate scroll region for its contrast table.
const contrasts = () => [...host.querySelectorAll("section .table-scroll:last-of-type tbody tr")];
async function select(id: string, value: string) {
  await act(async () => {
    const element = host.querySelector<HTMLSelectElement>(`#${id}`)!;
    element.value = value; element.dispatchEvent(new Event("change", { bubbles: true }));
  });
}
describe.each(["ru", "kk"] as const)("%s analysis v2 controls", (locale) => {
  it("defaults to S1–S3, reveals other families, marks BoQ5 and restores primary on toggle off", async () => {
    const t = dictionaries[locale];
    const original = structuredClone(researchAnalysisMock);
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(ResearchAnalysisResults, { analysis: researchAnalysisMock }))));
    expect(contrasts()).toHaveLength(6);
    for (const row of contrasts()) expect(row.textContent).toMatch(/^S[123] ·/);
    expect(host.querySelector('#analysis-variant option[value="ALL_BOQ5"]')).toBeNull();
    expect(host.querySelector("#analysis-family")).toBeNull();
    const toggle = host.querySelector<HTMLInputElement>("#analysis-additional")!;
    expect(toggle.parentElement?.textContent).toContain(t.ui.additionalAnalyses);
    await act(async () => toggle.click());
    expect(contrasts()).toHaveLength(20);
    for (const [id, label] of Object.entries(t.enums.contrast)) {
      expect(contrasts().some((row) => row.textContent?.startsWith(`${id} · ${label}`))).toBe(true);
    }
    for (const family of ["secondary", "exploratory"] as const) {
      await select("analysis-family", family);
      expect(contrasts()).toHaveLength(family === "secondary" ? 6 : 8);
      for (const row of contrasts()) expect(row.children[1].textContent).toBe(t.ui[family]);
    }
    for (const variant of ["ALL_BOQ5", "EXCL_INFRA_BOQ5"] as const) {
      await select("analysis-variant", variant);
      expect(host.querySelector<HTMLSelectElement>("#analysis-family")?.value).toBe("sensitivity");
      expect(host.querySelector<HTMLSelectElement>("#analysis-field")?.options).toHaveLength(1);
      expect(contrasts()).toHaveLength(10);
      expect(host.querySelectorAll(".research-analysis-stratum")).toHaveLength(1);
      expect(host.querySelector("h4")?.textContent).toContain(t.enums.analysisVariant[variant]);
      for (const row of contrasts()) {
        expect(row.classList.contains("research-sensitivity-row")).toBe(true);
        expect(row.textContent).toContain(t.ui.withoutDescription);
        expect(row.children[1].textContent).toBe(t.ui.sensitivity);
        expect(row.children[4].textContent).toBe("-25");
        expect(row.children[7].textContent).toBe("—");
        expect(row.children[8].textContent).toBe("—");
      }
      expect(host.querySelector(".dataset-note")?.textContent).toContain(t.ui.pilotHint);
      expect(host.textContent).not.toContain(t.ui.unknownVariant);
      expect(host.textContent).not.toContain(t.ui.unknownCategory);
    }
    await act(async () => toggle.click());
    expect(host.querySelector<HTMLSelectElement>("#analysis-variant")?.value).toBe("ALL");
    expect(contrasts()).toHaveLength(6);
    expect(researchAnalysisMock).toEqual(original);
  });
  it("keeps per-field S contrasts secondary according to the saved row family", async () => {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(ResearchAnalysisResults, { analysis: {
      ...researchAnalysisMock, condition_accuracy: [],
      contrasts: [{ ...researchAnalysisMock.contrasts[0], field_name: "currency", family: "secondary" }],
    } }))));
    expect(contrasts()).toHaveLength(0);
    await act(async () => host.querySelector<HTMLInputElement>("#analysis-additional")!.click());
    expect(contrasts()).toHaveLength(1);
    expect(contrasts()[0].children[1].textContent).toBe(dictionaries[locale].ui.secondary);
  });
});
