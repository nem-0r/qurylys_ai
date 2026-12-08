// @vitest-environment jsdom
/** GET-only existing synthetic task; actual BFF bytes and source DOM, no browser download claim. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationTaskPage } from "../src/components/annotation-task";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy, schemaLabel } from "../src/lib/annotation-copy";
const fixture = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("exports actual synthetic task JSONL from its detail screen (%s)", async (locale) => {
  const entry = fixture.tasks.find((task: { locale: string }) => task.locale === locale);
  const projectResponse = await nativeFetch(`${base}/api/v1/projects/${fixture.project_id}`);
  expect(projectResponse.status).toBe(200);
  expect((await projectResponse.json()).name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const taskPath = `/api/v1/eval/tasks/${entry.task_id}`;
  const taskResponse = await nativeFetch(`${base}${taskPath}`);
  expect(taskResponse.status).toBe(200);
  const task = await taskResponse.json();
  expect(task.project_id).toBe(fixture.project_id);
  expect(task.documents.every((doc: { document_id: string }) => doc.document_id === fixture.document_id)).toBe(true);
  const before = await nativeFetch(`${base}${taskPath}/scores`).then((r) => r.json());
  const requests: string[] = [];
  let received: Uint8Array | undefined, downloaded: Blob | undefined, filename: string | undefined;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    expect([taskPath, `${taskPath}/export`]).toContain(path);
    expect(init?.method ?? "GET").toBe("GET");
    requests.push(path);
    const response = await nativeFetch(`${base}${path}`, init);
    expect(response.status).toBe(200);
    if (path.endsWith("/export")) {
      expect(response.headers.get("content-type")).toContain("application/x-ndjson");
      received = new Uint8Array(await response.clone().arrayBuffer());
    }
    return response;
  });
  const NativeURL = URL;
  vi.stubGlobal("URL", class extends NativeURL {
    static createObjectURL = vi.fn((blob: Blob) => { downloaded = blob; return "blob:synthetic-export"; });
    static revokeObjectURL = vi.fn();
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { filename = this.download; });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const host = document.createElement("div"); document.body.append(host); const root = createRoot(host);
  const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationTaskPage, { taskId: entry.task_id })))));
    for (let i = 0; i < 100 && !host.querySelector(".ann-export button"); i++) await settle();
    expect(host.querySelector(".eyebrow")?.textContent).toBe(schemaLabel(annotationCopy(locale), task.schema));
    expect(host.querySelector(".eyebrow")?.textContent).not.toContain(task.schema);
    expect(requests).toEqual([taskPath]);
    expect(host.querySelector(".ann-export")?.textContent).toContain(annotationCopy(locale).exportHint);
    await act(async () => host.querySelector<HTMLButtonElement>(".ann-export button")!.click());
    for (let i = 0; i < 100 && !downloaded; i++) await settle();
    expect(downloaded).toBeDefined(); expect(received).toBeDefined();
    expect(new Uint8Array(await downloaded!.arrayBuffer())).toEqual(received);
    const rows = (await downloaded!.text()).trim().split("\n").map((line) => JSON.parse(line));
    expect(rows[0]).toMatchObject({ type: "meta", task_id: entry.task_id });
    expect(rows.some((row) => row.type === "gold")).toBe(true);
    expect(filename).toBe(`annotation-${entry.task_id}.jsonl`);
    await settle(); expect(URL.revokeObjectURL).toHaveBeenCalledExactlyOnceWith("blob:synthetic-export");
    const after = await nativeFetch(`${base}${taskPath}/scores`).then((r) => r.json());
    expect(after).toEqual(before);
    expect(requests).toEqual([taskPath, `${taskPath}/export`]);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
