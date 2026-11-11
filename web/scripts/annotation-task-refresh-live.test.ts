// @vitest-environment jsdom
/** GET-only checks on existing synthetic annotation tasks. No labels or scores written. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationTaskPage } from "../src/components/annotation-task";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { TaskDetail } from "../src/lib/api/annotation-types";

const fixture: { project_id: string; tasks: { task_id: string }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("retains task context through interrupted task GET and real BFF recovery (%s)", async (locale) => {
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
  let readStatus = 200, reads = 0;
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(tasks.some((task) => path === `/api/v1/eval/tasks/${task.id}`)).toBe(true);
    expect(init?.method ?? "GET").toBe("GET");
    if (readStatus !== 200) return Promise.resolve(Response.json({ status: readStatus, title: "Synthetic read interruption" }, { status: readStatus }));
    reads++;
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
    const copy = annotationCopy(locale);
    const name = host.querySelector<HTMLInputElement>('input[name="annotator"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(name, "Synthetic unsaved name");
      name.dispatchEvent(new Event("input", { bubbles: true }));
    });
    name.focus();
    readStatus = 503;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", tasks[0].id] }); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 40)); });
    expect(host.querySelector('input[name="annotator"]')).toBe(name);
    expect(document.activeElement).toBe(name);
    expect(name.value).toBe("Synthetic unsaved name");
    expect(host.querySelector('select[name="document-language"]')).toBe(select);
    expect(select.value).not.toBe("");
    expect(host.textContent).toContain(copy.taskRefreshFailed);
    for (const button of host.querySelectorAll<HTMLButtonElement>('tbody button')) expect(button.disabled).toBe(true);
    readStatus = 200;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", tasks[0].id] }); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 40)); });
    expect(reads).toBe(1);
    expect(host.querySelector('input[name="annotator"]')).toBe(name);
    expect(name.value).toBe("Synthetic unsaved name");
    expect(host.textContent).not.toContain(copy.taskRefreshFailed);
    readStatus = 403;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", tasks[0].id] }); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 40)); });
    expect(host.textContent).not.toContain(tasks[0].name);
    readStatus = 503;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", tasks[0].id] }); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 40)); });
    expect(host.textContent).not.toContain(tasks[0].name);
    readStatus = 200;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", tasks[0].id] }); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 40)); });
    expect(reads).toBe(2);
    expect(host.textContent).toContain(tasks[0].name);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
