// @vitest-environment jsdom
/** GET-only synthetic-project check through the real BFF; failures injected in client. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { CreateTask } from "../src/components/annotation-page";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import { api } from "../src/lib/api/client";
const state: { project_id: string; tasks: { task_id: string }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("fences task creation during document read failure (%s)", async (locale) => {
  const taskResponse = await nativeFetch(`${base}/api/v1/eval/tasks/${state.tasks[0].task_id}`);
  expect(taskResponse.status).toBe(200);
  const task = await taskResponse.json();
  expect(task.project_id).toBe(state.project_id);
  expect(task.name.startsWith("Synthetic ")).toBe(true);
  let failure = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path.startsWith(`/api/v1/projects/${state.project_id}/documents`)).toBe(true);
    expect(init?.method ?? "GET").toBe("GET");
    return failure ? Promise.resolve(Response.json({ status: failure, title: "Client-injected" }, { status: failure })) : nativeFetch(`${base}${path}`, init);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(CreateTask, { projectId: state.project_id, projects: [{ id: state.project_id, name: "Synthetic fixture" }] })))));
    for (let i = 0; i < 100 && !host.querySelector('input[name="document"]'); i++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    const selected = host.querySelector<HTMLInputElement>('input[name="document"]')!;
    expect(selected).not.toBeNull();
    await act(async () => selected.click());
    const create = host.querySelector<HTMLButtonElement>('button[type="submit"]')!;
    expect(create.textContent).toBe(annotationCopy(locale).createTask);
    for (const status of [403, 503, 0]) {
      failure = status;
      await act(async () => { await client.refetchQueries({ queryKey: ["documents", state.project_id] }); });
      await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
      expect(create.disabled).toBe(!!status);
      if (status) {
        expect(host.querySelector('input[name="document"]')).toBeNull();
        await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
      } else expect(host.querySelector<HTMLInputElement>(`input[value="${selected.value}"]`)!.checked).toBe(true);
    }
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("keeps the pending request's project after an external workspace change (%s)", async (locale) => {
  const projectsResponse = await nativeFetch(`${base}/api/v1/projects?limit=50`);
  expect(projectsResponse.status).toBe(200);
  const projects: { items: { id: string; name: string }[] } = await projectsResponse.json();
  const other = projects.items.find((p) => p.id !== state.project_id && p.name.startsWith("Synthetic "));
  expect(other).toBeDefined();
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const sent: { project_id: string; document_ids: string[] }[] = [];
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    if (path === "/api/v1/eval/tasks" && init?.method === "POST") {
      sent.push(JSON.parse(String(init.body)));
      await gate;
      return Response.json({ status: 503, title: "Client-injected" }, { status: 503 });
    }
    expect(init?.method ?? "GET").toBe("GET");
    expect(path.startsWith(`/api/v1/projects/${state.project_id}/documents`)).toBe(true);
    return nativeFetch(`${base}${path}`, init);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const render = async (projectId: string) => {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(CreateTask, {
      projectId, projects: [{ id: state.project_id, name: "Synthetic fixture" }, other!],
    })))));
  };
  try {
    await act(async () => { await client.prefetchQuery({ queryKey: ["documents", state.project_id], queryFn: () => api.documents(state.project_id) }); });
    await render(state.project_id);
    const name = host.querySelector<HTMLInputElement>('input[name="task-name"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(name, "Synthetic pending create");
      name.dispatchEvent(new Event("input", { bubbles: true }));
      host.querySelector<HTMLInputElement>('input[name="document"]')!.click();
    });
    const selected = host.querySelector<HTMLInputElement>('input[name="document"]:checked')!.value;
    await act(async () => host.querySelector<HTMLButtonElement>('button[type="submit"]')!.click());
    await render(other!.id);
    expect(sent).toEqual([{ name: "Synthetic pending create", project_id: state.project_id, document_ids: [selected], schema: "contract_v1", mode: "blind", guideline_version: "ag-1", annotators_required: 2 }]);
    expect(host.querySelector<HTMLSelectElement>('select[name="project"]')!.value).toBe(state.project_id);
    expect(host.querySelector<HTMLInputElement>('input[name="document"]:checked')!.value).toBe(selected);
    expect(host.querySelector("form")!.getAttribute("aria-busy")).toBe("true");
    await act(async () => { release(); await gate; });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(name.value).toBe("Synthetic pending create");
    expect(host.querySelector<HTMLSelectElement>('select[name="project"]')!.value).toBe(state.project_id);
    expect(host.querySelector<HTMLInputElement>('input[name="document"]:checked')!.value).toBe(selected);
    expect(host.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(false);
  } finally {
    await act(async () => { release(); await gate; });
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
