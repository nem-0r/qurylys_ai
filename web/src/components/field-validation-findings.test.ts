// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import type { ExtractedField, FindingsPage } from "@/lib/api/types";
import { LocalePreview } from "./i18n-provider";
import { FieldValidationFindings } from "./field-validation-findings";
let root: Root, host: HTMLDivElement, client: QueryClient;
let signals: AbortSignal[];
async function show(projects: string[]) {
  await act(async () => root.render(createElement(LocalePreview, { locale: "ru" },
    createElement(QueryClientProvider, { client }, projects.map((projectId, i) => createElement(FieldValidationFindings, {
      key: i, projectId, field: { id: `field-${i}`, validation_status: "warning" } as ExtractedField,
    }))))));
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div"); document.body.append(host); root = createRoot(host); signals = [];
  vi.spyOn(api, "findings").mockImplementation((_project, signal) => {
    signals.push(signal!);
    return new Promise<FindingsPage>((_resolve, reject) => signal!.addEventListener("abort", () => reject(signal!.reason), { once: true }));
  });
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
it("cancels the project snapshot when its last field closes", async () => {
  await show(["p"]); expect(signals).toHaveLength(1); expect(signals[0].aborted).toBe(false);
  await show([]); expect(signals[0].aborted).toBe(true);
  expect(client.getQueryData(["findings", "p"])).toBeUndefined();
});
it("shares one chain across cards and keeps it alive while another card needs it", async () => {
  await show(["p", "p"]); expect(api.findings).toHaveBeenCalledTimes(1);
  await show(["p"]); expect(signals[0].aborted).toBe(false);
  await show([]); expect(signals[0].aborted).toBe(true);
});
it("cancels the old project on a project switch without aborting the new one", async () => {
  await show(["old"]); await show(["new"]);
  expect(signals).toHaveLength(2); expect(signals[0].aborted).toBe(true); expect(signals[1].aborted).toBe(false);
  expect(api.findings).toHaveBeenLastCalledWith("new", signals[1]);
});
