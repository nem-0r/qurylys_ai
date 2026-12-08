// @vitest-environment jsdom
/** GET-only synthetic BFF data; Navigation API events are simulated, not native traversal. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { CreateTask } from "../src/components/annotation-page";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
const state: { project_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("retains an unsaved task after simulated cancelled history departure (%s)", async (locale) => {
  const response = await nativeFetch(`${base}/api/v1/projects/${state.project_id}`);
  expect(response.status).toBe(200);
  const project = await response.json();
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const navigation = new EventTarget();
  vi.stubGlobal("navigation", navigation);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  let reads = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    expect(String(input)).toBe(`/api/v1/projects/${state.project_id}/documents?limit=50`);
    expect(init?.method ?? "GET").toBe("GET");
    reads++;
    const response = await nativeFetch(`${base}${String(input)}`, init);
    expect(response.status).toBe(200);
    return response;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const settle = () => act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
  const traverse = () => {
    const event = new Event("navigate", { cancelable: true });
    Object.assign(event, { navigationType: "traverse", destination: { url: new URL("/projects", location.href).href, sameDocument: true } });
    navigation.dispatchEvent(event);
    return event.defaultPrevented;
  };
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(CreateTask, { projectId: state.project_id, projects: [project] })))));
    for (let i = 0; i < 100 && !host.querySelector('input[name="document"]'); i++) await settle();
    expect(host.querySelector('input[name="document"]')).not.toBeNull();
    expect(traverse()).toBe(false);
    const input = host.querySelector<HTMLInputElement>('input[name="task-name"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "Synthetic local history draft");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(traverse()).toBe(true);
    expect(confirm).toHaveBeenCalledExactlyOnceWith(annotationCopy(locale).leaveUnsaved);
    expect(input.value).toBe("Synthetic local history draft");
    confirm.mockReturnValue(true);
    expect(traverse()).toBe(false);
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(reads).toBe(1);
    await act(async () => root.render(null));
    expect(traverse()).toBe(false);
    expect(confirm).toHaveBeenCalledTimes(2);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
