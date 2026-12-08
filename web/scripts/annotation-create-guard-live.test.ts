// @vitest-environment jsdom
/** Synthetic task creation via actual BFF/API; source DOM, no PDF paint or models. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { CreateTask } from "../src/components/annotation-page";
import { LocalePreview } from "../src/components/i18n-provider";
import type { AnnotationTask } from "../src/lib/api/annotation-types";
import { annotationCopy } from "../src/lib/annotation-copy";

const state: { project_id: string; document_id: string; boq_document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("creates exactly one task for rapid submissions through real BFF (%s)", async (locale) => {
  const projectResponse = await nativeFetch(`${base}/api/v1/projects/${state.project_id}`);
  expect(projectResponse.status).toBe(200);
  const project = await projectResponse.json();
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const unloading = () => {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const name = `Synthetic create serialization ${locale} ${Date.now()}`;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let writes = 0, release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === "/api/v1/eval/tasks" || path.startsWith(`/api/v1/projects/${state.project_id}/documents`)).toBe(true);
    if (init?.method === "POST") { writes++; await gate; }
    return nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(CreateTask, { projectId: state.project_id, projects: [project] })))));
    for (let i = 0; i < 100 && !host.querySelector('input[name="document"]'); i++) await settle();
    expect(unloading()).toBe(false);
    const input = host.querySelector<HTMLInputElement>('input[name="task-name"]')!;
    const documentInput = host.querySelector<HTMLInputElement>(`input[name="document"][value="${state.document_id}"]`)!;
    expect(documentInput).not.toBeNull();
    const submitForm = () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await act(async () => { submitForm(); });
    expect(writes).toBe(0);
    expect(document.activeElement).toBe(input);
    expect(document.getElementById(input.getAttribute("aria-describedby")!)?.textContent).toBe(annotationCopy(locale).nameRequired);
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, name);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => { submitForm(); });
    expect(writes).toBe(0);
    expect(document.activeElement).toBe(documentInput);
    const documentGroup = host.querySelector("fieldset.ann-docs")!;
    expect(document.getElementById(documentGroup.getAttribute("aria-describedby")!)?.textContent).toBe(annotationCopy(locale).pickDocuments);
    await act(async () => { documentInput.click(); });
    expect(documentGroup.getAttribute("aria-invalid")).toBe("false");
    expect(unloading()).toBe(true);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const link = document.createElement("a"); link.href = "/projects"; host.append(link);
    const departure = new MouseEvent("click", { bubbles: true, cancelable: true });
    link.dispatchEvent(departure);
    expect(departure.defaultPrevented).toBe(true);
    expect(confirm).toHaveBeenCalledExactlyOnceWith(annotationCopy(locale).leaveUnsaved);
    expect(writes).toBe(0);
    const form = host.querySelector("form")!;
    await act(async () => {
      for (let i = 0; i < 3; i++) form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await settle();
    expect(writes).toBe(1);
    expect(form.getAttribute("aria-busy")).toBe("true");
    expect(unloading()).toBe(true);
    await act(async () => { release(); });
    for (let i = 0; i < 100 && form.getAttribute("aria-busy") !== "false"; i++) await settle();
    expect(form.getAttribute("aria-busy")).toBe("false");
    expect(unloading()).toBe(false);
    expect(host.querySelector('[role="alert"]')).toBeNull();
    const response = await nativeFetch(`${base}/api/v1/eval/tasks?project_id=${state.project_id}`);
    expect(response.status).toBe(200);
    const tasks: AnnotationTask[] = await response.json();
    const saved = tasks.filter((task) => task.name === name);
    expect(saved).toHaveLength(1);
    expect(saved[0]).toMatchObject({ project_id: state.project_id, schema: "contract_v1", mode: "blind" });
    const detailResponse = await nativeFetch(`${base}/api/v1/eval/tasks/${saved[0].id}`);
    expect(detailResponse.status).toBe(200);
    const detail = await detailResponse.json();
    expect(detail.documents.map((doc: { document_id: string }) => doc.document_id)).toEqual([state.document_id]);
    expect(writes).toBe(1);
  } finally {
    release();
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});

it.each(["ru", "kk"] as const)("preserves the explicit BoQ sample size through real BFF (%s)", async (locale) => {
  const projectResponse = await nativeFetch(`${base}/api/v1/projects/${state.project_id}`);
  expect(projectResponse.status).toBe(200);
  const project = await projectResponse.json();
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const name = `Synthetic exact sample ${locale} ${Date.now()}`;
  const taskList = async () => {
    const response = await nativeFetch(`${base}/api/v1/eval/tasks?project_id=${state.project_id}`);
    expect(response.status).toBe(200);
    return (await response.json() as AnnotationTask[]).filter((task) => task.name === name);
  };
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let writes = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path === "/api/v1/eval/tasks" || path.startsWith(`/api/v1/projects/${state.project_id}/documents`)).toBe(true);
    if (init?.method === "POST") {
      writes++;
      expect(JSON.parse(String(init.body))).toMatchObject({ name, document_ids: [state.boq_document_id], boq_sample_pages: 3 });
    }
    return nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  const fill = async (input: HTMLInputElement | HTMLSelectElement, value: string) => act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value")!.set!.call(input, value);
    input.dispatchEvent(new Event(input instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
  });
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(CreateTask, { projectId: state.project_id, projects: [project] })))));
    await fill(host.querySelector<HTMLSelectElement>('select[name="schema"]')!, "boq_v1");
    for (let i = 0; i < 100 && !host.querySelector(`input[name="document"][value="${state.boq_document_id}"]`); i++) await settle();
    const selected = host.querySelector<HTMLInputElement>(`input[name="document"][value="${state.boq_document_id}"]`)!;
    expect(selected).not.toBeNull();
    await fill(host.querySelector<HTMLInputElement>('input[name="task-name"]')!, name);
    await act(async () => selected.click());
    const sample = host.querySelector<HTMLInputElement>('input[name="sample-pages"]')!;
    const form = host.querySelector("form")!;
    for (const value of ["", "0", "-1", "21", "2.5", "1e2"]) {
      await fill(sample, value);
      await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
      expect(writes).toBe(0);
      expect(document.activeElement).toBe(sample);
      expect(sample.value).toBe(value);
      expect(sample.getAttribute("aria-invalid")).toBe("true");
      expect(document.getElementById(sample.getAttribute("aria-describedby")!)?.textContent).toBe(annotationCopy(locale).samplePagesInvalid);
    }
    expect(await taskList()).toEqual([]);
    await fill(sample, "3");
    await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    for (let i = 0; i < 100 && form.getAttribute("aria-busy") !== "false"; i++) await settle();
    expect(writes).toBe(1);
    expect(host.querySelector('[role="alert"]')).toBeNull();
    const saved = await taskList();
    expect(saved).toHaveLength(1);
    expect(saved[0]).toMatchObject({ schema: "boq_v1", mode: "blind", boq_sample_pages: 3 });
    const detailResponse = await nativeFetch(`${base}/api/v1/eval/tasks/${saved[0].id}`);
    expect(detailResponse.status).toBe(200);
    const detail = await detailResponse.json();
    expect(detail.documents.map((doc: { document_id: string }) => doc.document_id)).toEqual([state.boq_document_id]);
    expect(detail.documents[0].assignments).toEqual([]);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
