// @vitest-environment jsdom
/** GET-only checks on existing synthetic annotation tasks. No labels or scores written. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationTaskPage } from "../src/components/annotation-task";
import { LocalePreview } from "../src/components/i18n-provider";
import { dictionaries } from "../src/lib/locale-store";
import { enumLabel } from "../src/lib/enum-label";
import type { TaskDetail } from "../src/lib/api/annotation-types";

const fixture: { project_id: string; tasks: { task_id: string }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("resets language filter between cached synthetic tasks through local BFF (%s)", async (locale) => {
  const tasks: TaskDetail[] = [];
  for (const task of fixture.tasks.slice(0, 2)) {
    const response = await nativeFetch(`${base}/api/v1/eval/tasks/${task.task_id}`);
    expect(response.status).toBe(200);
    const detail: TaskDetail = await response.json();
    expect(detail.project_id).toBe(fixture.project_id);
    expect(detail.name.startsWith("Synthetic ")).toBe(true);
    tasks.push(detail);
  }
  expect(tasks).toHaveLength(2);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(tasks.some((task) => path === `/api/v1/eval/tasks/${task.id}`)).toBe(true);
    expect(init?.method ?? "GET").toBe("GET");
    return nativeFetch(`${base}${path}`, init);
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  for (const task of tasks) client.setQueryData(["annotation-task", task.id], task);
  const render = (id: string) => act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationTaskPage, { taskId: id })))));
  try {
    await render(tasks[0].id);
    const select = host.querySelector<HTMLSelectElement>('select[name="document-language"]')!;
    expect(select.options.length).toBeGreaterThan(1);
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")!.set!.call(select, select.options[1].value);
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(select.value).not.toBe("");
    const tabs = [...host.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1, -1]);
    await act(async () => tabs[0].focus());
    for (const [key, from, to] of [["ArrowRight", 0, 1], ["End", 1, 2], ["ArrowRight", 2, 0], ["ArrowLeft", 0, 2], ["Home", 2, 0]] as const) {
      const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
      await act(async () => tabs[from].dispatchEvent(event));
      expect(event.defaultPrevented).toBe(true);
      expect(document.activeElement).toBe(tabs[to]);
      expect(tabs.map((tab) => tab.tabIndex)).toEqual(tabs.map((_, i) => i === to ? 0 : -1));
      expect(tabs[0].getAttribute("aria-selected")).toBe("true");
      expect(host.querySelector('select[name="document-language"]')).toBe(select);
      expect(select.value).not.toBe("");
    }
    expect(host.querySelector<HTMLElement>('[role="tabpanel"]')!.tabIndex).toBe(0);
    await render(tasks[1].id);
    expect(host.querySelector<HTMLSelectElement>('select[name="document-language"]')!.value).toBe("");
    expect(host.querySelectorAll("tbody tr")).toHaveLength(tasks[1].documents.length);
    const t = dictionaries[locale];
    const typeLabels = [...host.querySelectorAll("tbody tr td:first-child .muted")].map((node) => node.textContent);
    expect(typeLabels).toEqual(tasks[1].documents.map((doc) => enumLabel({ contract: t.projects.contract, boq: t.projects.boq }, doc.doc_type, t.ui.unknownDocType)));

  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
