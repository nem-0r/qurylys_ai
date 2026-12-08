// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { annotationApi } from "@/lib/api/annotation";
import { annotationCopy } from "@/lib/annotation-copy";
import { AnnotationExport } from "./annotation-export";
import { LocalePreview } from "./i18n-provider";
let root: Root, host: HTMLDivElement;
const files: { name: string; href: string }[] = [];
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const NativeURL = URL;
  vi.stubGlobal("URL", class extends NativeURL {
    static createObjectURL = vi.fn(() => "blob:annotation-export");
    static revokeObjectURL = vi.fn();
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    files.push({ name: this.download, href: this.href });
  });
  files.length = 0;
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount()); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
});
async function show(locale: "ru" | "kk", taskId = "t1", readBlocked = false) {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(AnnotationExport, { taskId, readBlocked }))));
}
async function click() { await act(async () => host.querySelector<HTMLButtonElement>("button")!.click()); }

describe.each(["ru", "kk"] as const)("%s annotation export", (locale) => {
  it("downloads exact JSONL on explicit click via same-origin GET, then releases its URL", async () => {
    const payload = '{"type":"meta","task_id":"t1"}\n{"type":"gold","canonical":"123.45"}\n';
    const network = vi.fn(async () => new Response(payload, { headers: { "content-type": "application/x-ndjson" } }));
    vi.stubGlobal("fetch", network);
    await show(locale);
    expect(host.textContent).toContain(annotationCopy(locale).exportHint);
    expect(network).not.toHaveBeenCalled();
    await click();
    expect(network).toHaveBeenCalledTimes(1);
    const [path, init] = network.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe("/api/v1/eval/tasks/t1/export");
    expect(init.method ?? "GET").toBe("GET");
    expect(init.credentials).toBe("same-origin"); expect(init.redirect).toBe("error");
    expect(new Headers(init.headers).has("Authorization")).toBe(false);
    const blob = vi.mocked(URL.createObjectURL).mock.calls[0][0] as Blob;
    expect(await blob.text()).toBe(payload);
    expect(files).toEqual([{ name: "annotation-t1.jsonl", href: "blob:annotation-export" }]);
    await new Promise((resolve) => setTimeout(resolve, 5));
    expect(URL.revokeObjectURL).toHaveBeenCalledExactlyOnceWith("blob:annotation-export");
    expect(document.querySelector('a[download]')).toBeNull();
  });
  it("localizes a failed GET, creates no error file, and permits retry", async () => {
    const network = vi.fn()
      .mockResolvedValueOnce(Response.json({ status: 503, title: "Private server details" }, { status: 503 }))
      .mockResolvedValueOnce(new Response('{"type":"meta"}\n'));
    vi.stubGlobal("fetch", network);
    await show(locale); await click();
    expect(host.querySelector('[role="alert"]')).not.toBeNull();
    expect(host.textContent).not.toContain("Private server details");
    expect(URL.createObjectURL).not.toHaveBeenCalled(); expect(files).toHaveLength(0);
    await click();
    expect(files).toHaveLength(1); expect(host.querySelector('[role="alert"]')).toBeNull();
  });
  it("prevents duplicate pending transfers and reports progress", async () => {
    let finish!: (blob: Blob) => void;
    const request = vi.spyOn(annotationApi, "export").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    await show(locale);
    await act(async () => { const button = host.querySelector<HTMLButtonElement>("button")!; button.click(); button.click(); });
    expect(request).toHaveBeenCalledTimes(1);
    expect(host.querySelector('[role="status"]')?.textContent).toBe(annotationCopy(locale).exportPending);
    expect(host.querySelector("button")!.disabled).toBe(true);
    await act(async () => finish(new Blob(["synthetic"])));
    expect(files).toHaveLength(1); expect(host.querySelector("button")!.disabled).toBe(false);
  });
  it.each(["navigation", "refusal"] as const)("discards a late response after %s, even if the transport ignores abort", async (cause) => {
    let finish!: (blob: Blob) => void;
    const request = vi.spyOn(annotationApi, "export").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    await show(locale); await click();
    const signal = request.mock.calls[0][1]!;
    await show(locale, cause === "navigation" ? "t2" : "t1", cause === "refusal");
    expect(signal.aborted).toBe(true);
    await act(async () => finish(new Blob(["old task content"])));
    expect(files).toHaveLength(0); expect(URL.createObjectURL).not.toHaveBeenCalled();
    if (cause === "refusal") {
      expect(host.querySelector("button")!.disabled).toBe(true);
      await show(locale); expect(host.querySelector("button")!.disabled).toBe(false);
    }
  });
});
it("encodes the task path and uses a safe local filename", async () => {
  const network = vi.fn(async () => new Response("synthetic")); vi.stubGlobal("fetch", network);
  await show("ru", "task/../?x"); await click();
  expect((network.mock.calls[0] as unknown as [string])[0]).toBe("/api/v1/eval/tasks/task%2F..%2F%3Fx/export");
  expect(files[0].name).toBe("annotation-task_____x.jsonl");
});
