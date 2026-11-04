import { API_URL } from "./live-transport";
/** Mounted UI + real local API. Mutates only the explicitly identified synthetic smoke project. */
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { mkdir, writeFile } from "node:fs/promises";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";
import type { Finding, FindingsPage } from "../src/lib/api/types";
import { dictionaries } from "../src/lib/locale-store";
import { LocalePreview } from "../src/components/i18n-provider";

const state = vi.hoisted(() => ({ projectId: "" }));
vi.mock("../src/components/providers", () => ({ useWorkspace: () => ({
  projectId: state.projectId, isPending: false, isError: false, refetch: vi.fn(),
}) }));
import { ValidationPage } from "../src/components/validation-page";

it("runs validation once, saves one finding, and reconciles a simulated lost PATCH response with real API reads", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const projectId = process.env.WEB_VALIDATION_ACTIONS_SMOKE_PROJECT;
  expect(projectId, "Set WEB_VALIDATION_ACTIONS_SMOKE_PROJECT to the existing validation synthetic smoke project ID").toBeTruthy();
  const project = await api.project(projectId!);
  expect(project.name).toBe("Validation web smoke (synthetic)");
  expect(project.description).toBe("Synthetic fixture smoke; no hosted calls");
  const documents = await api.documents(project.id);
  expect(documents.map((document) => document.filename_original).sort()).toEqual(["boq_ru_arith_error.pdf", "contract_ru_boq.pdf"]);
  const before = await api.findings(project.id);
  expect(before.run).not.toBeNull();
  state.projectId = project.id;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } } });
  client.setQueryData(["findings", project.id], before);
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const validate = vi.spyOn(api, "validate");
  const patchReal = api.updateFinding;
  const patch = vi.spyOn(api, "updateFinding");
  const t = dictionaries.ru;
  const button = (text: string, scope: ParentNode = document) => {
    const result = [...scope.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === text);
    if (!result) throw new Error(`Missing button: ${text}`);
    return result;
  };
  const waitFor = async (check: () => boolean) => {
    const end = Date.now() + 15_000;
    while (!check() && Date.now() < end) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(check()).toBe(true);
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale: "ru" }, createElement(QueryClientProvider, { client }, createElement(ValidationPage)))));
    const start = button(t.validation.start);
    await act(async () => { start.click(); start.click(); });
    await waitFor(() => client.isMutating() === 0 && validate.mock.calls.length > 0);
    expect(validate).toHaveBeenCalledExactlyOnceWith(project.id);
    const current = client.getQueryData<FindingsPage>(["findings", project.id])!;
    expect(current.run?.id).not.toBe(before.run!.id);
    expect(current.items.length).toBeGreaterThan(0);
    const target = current.items[0];
    const detailBefore = await api.finding(target.id);
    const card = [...host.querySelectorAll(".finding")].find((item) => item.textContent?.includes(target.explanation))!;
    await act(async () => button(t.validation.review, card).click());
    await waitFor(() => !!document.querySelector("form select") && !document.querySelector<HTMLSelectElement>("form select")!.disabled);
    const selected = document.querySelector<HTMLSelectElement>("form select")!.value;
    // Exercise a real commit followed by an intentionally lost response. Reads remain real.
    patch.mockImplementationOnce(async (...args) => {
      await patchReal(...args);
      throw new Error("Synthetic lost response after confirmed PATCH");
    });
    const form = document.querySelector("form")!;
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await waitFor(() => client.isMutating() === 0 && patch.mock.calls.length > 0);
    expect(patch).toHaveBeenCalledExactlyOnceWith(target.id, { status: selected, expected_version: detailBefore.version, comment: null });
    const detail: Finding = await api.finding(target.id);
    expect(detail.version).toBe(detailBefore.version + 1);
    expect(detail.status).toBe(selected);
    expect(detail.events!.length).toBe(detailBefore.events!.length + 1);
    expect(client.getQueryData(["finding", target.id])).toEqual(detail);
    const fresh = client.getQueryData<FindingsPage>(["findings", project.id])!;
    expect(fresh.items.find((item) => item.id === target.id)?.status).toBe(detail.status);
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(`v${detail.version}`);
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(t.validation.decisionUncertain);
    await act(async () => root.render(createElement(LocalePreview, { locale: "kk" }, createElement(QueryClientProvider, { client }, createElement(ValidationPage)))));
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(dictionaries.kk.validation.decisionUncertain);
    const artifact = { project_id: project.id, run_before: before.run!.id, run_after: current.run!.id, finding_id: detail.id, before_version: detailBefore.version, after_version: detail.version, status: detail.status, validation_posts: validate.mock.calls.length, finding_patches: patch.mock.calls.length, counts: fresh.counts, checks: "Mounted jsdom UI, real :8001 HTTP; rapid duplicate events; simulated loss after real PATCH commit; authoritative detail/list/history; RU/KK uncertainty label. No upload, models, external services or browser pixel verification." };
    await mkdir(".smoke", { recursive: true });
    await writeFile(".smoke/validation-actions-api-smoke.json", JSON.stringify(artifact, null, 2));
    console.info(JSON.stringify(artifact));
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove();
    vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
