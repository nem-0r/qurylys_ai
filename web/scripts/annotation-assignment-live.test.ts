// @vitest-environment jsdom
/** Synthetic tasks/assignments only. Real BFF transport, source DOM, no PDF paint. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationTaskPage } from "../src/components/annotation-task";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { TaskDetail } from "../src/lib/api/annotation-types";

const state: { project_id: string; document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : {
    method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  expect(response.status).toBe(body === undefined ? 200 : 201);
  return response.json();
}

it.each(["ru", "kk"] as const)("assigns only the first rapid action through real BFF (%s)", async (locale) => {
  const project = await request(`/projects/${state.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", {
    name: `Synthetic assignment guard ${locale}`, project_id: state.project_id, document_ids: [state.document_id],
    schema: "contract_v1", mode: "blind", guideline_version: "ag-1",
  });
  localStorage.clear();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let writes = 0, release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect([`/api/v1/eval/tasks/${task.id}`, `/api/v1/eval/tasks/${task.id}/assignments`]).toContain(path);
    if (init?.method === "POST") { writes++; await gate; }
    return nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationTaskPage, { taskId: task.id })))));
    for (let i = 0; i < 100 && !host.querySelector('input[name="annotator"]'); i++) await settle();
    const name = host.querySelector<HTMLInputElement>('input[name="annotator"]')!;
    const blankButton = host.querySelector<HTMLButtonElement>("tbody button")!;
    await act(async () => { blankButton.focus(); blankButton.click(); });
    expect(document.activeElement).toBe(name);
    expect(name.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(name.getAttribute("aria-describedby") ?? "")?.textContent).toBe(annotationCopy(locale).nameRequiredAssign);
    expect(writes).toBe(0);
    expect((await request(`/eval/tasks/${task.id}`)).documents[0].assignments).toHaveLength(0);
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(name, "Synthetic-Assignment-A");
      name.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const buttons = [...host.querySelectorAll<HTMLButtonElement>("tbody button")];
    const copy = annotationCopy(locale);
    expect(buttons.map((button) => button.textContent)).toEqual([`${copy.assignAs} A`, `${copy.assignAs} B`]);
    await act(async () => { buttons[0].click(); buttons[1].click(); buttons[0].click(); });
    await settle();
    expect(writes).toBe(1);
    expect(buttons.every((button) => button.disabled)).toBe(true);
    await act(async () => { release(); });
    for (let i = 0; i < 100 && !host.querySelector('a[href*="annotator=Synthetic-Assignment-A&role=A"]'); i++) await settle();
    expect(host.querySelector('a[href*="annotator=Synthetic-Assignment-A&role=A"]')).not.toBeNull();
    expect(buttons[0].disabled).toBe(true);
    expect(buttons[1].disabled).toBe(false);
    const saved: TaskDetail = await request(`/eval/tasks/${task.id}`);
    expect(saved.documents[0].assignments).toHaveLength(1);
    expect(saved.documents[0].assignments[0]).toMatchObject({ annotator: "Synthetic-Assignment-A", role: "A", submitted: false });
    expect(writes).toBe(1);
  } finally {
    release();
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
