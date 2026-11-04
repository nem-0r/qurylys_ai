// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import type { UploadResponse } from "@/lib/api/types";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { UploadDropzone } from "./upload-dropzone";

vi.mock("./job-progress", () => ({ JobProgress: ({ initial }: { initial: { id: string } }) => createElement("div", { "data-job": initial.id }) }));
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
function pdf(read: () => Promise<string> = async () => "%PDF-", name = "synthetic.pdf", size = 100) {
  const file = new File(["%PDF-synthetic"], name, { type: "application/pdf" });
  Object.defineProperty(file, "size", { value: size });
  vi.spyOn(file, "slice").mockImplementation(() => ({ text: read }) as Blob);
  return file;
}
const receipt = { document_id: "doc-a", job_id: "job-a", job: { id: "job-a" } } as UploadResponse;
let root: Root;
let container: HTMLDivElement;
let client: QueryClient;
let upload: MockInstance<typeof api.upload>;
async function show(projectId = "project-a", locale: Locale = "ru") {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(UploadDropzone, { projectId })))));
}
function drop(file: File) {
  const event = new Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { files: [file] } });
  container.querySelector(".dropzone")!.dispatchEvent(event);
}
function chooseKind(kind: string) {
  const select = container.querySelector("select")!;
  select.value = kind;
  select.dispatchEvent(new Event("change", { bubbles: true }));
}
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 5)); }); }
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  upload = vi.spyOn(api, "upload").mockResolvedValue(receipt);
  container = document.createElement("div"); document.body.append(container);
  root = createRoot(container);
});
afterEach(async () => {
  await act(async () => root.unmount());
  client.clear(); container.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe("PDF upload action lifecycle", () => {
  it("blocks the picker and type selector while reading the PDF header", async () => {
    const header = deferred<string>();
    await show();
    await act(async () => drop(pdf(() => header.promise)));
    await flush();
    expect(container.querySelector<HTMLButtonElement>(".dropzone")!.disabled).toBe(true);
    expect(container.querySelector<HTMLSelectElement>("select")!.disabled).toBe(true);
    expect(container.querySelector<HTMLInputElement>('input[type="file"]')!.disabled).toBe(true);
    expect(container.querySelector(".upload-panel")!.getAttribute("aria-busy")).toBe("true");
    expect(upload).not.toHaveBeenCalled();
    await act(async () => header.resolve("%PDF-")); await flush();
  });
  it("accepts only one drop before React renders or header reads complete", async () => {
    const first = deferred<string>(), second = deferred<string>();
    await show();
    await act(async () => { drop(pdf(() => first.promise)); drop(pdf(() => second.promise)); });
    await act(async () => { first.resolve("%PDF-"); second.resolve("%PDF-"); }); await flush();
    expect(upload).toHaveBeenCalledTimes(1);
  });
  it("guards picker changes and drops until the network request settles", async () => {
    const response = deferred<UploadResponse>(); upload.mockReturnValueOnce(response.promise);
    const first = pdf(), ignored = pdf();
    await show();
    const picker = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(picker, "files", { value: [first] });
    await act(async () => picker.dispatchEvent(new Event("change", { bubbles: true })));
    await flush();
    await act(async () => { drop(ignored); picker.dispatchEvent(new Event("change", { bubbles: true })); });
    expect(upload).toHaveBeenCalledExactlyOnceWith("project-a", first, "contract");
    expect(ignored.slice).not.toHaveBeenCalled();
    expect(picker.value).toBe("");
    await act(async () => response.resolve(receipt)); await flush();
    expect(picker.disabled).toBe(false);
  });
  it("captures the chosen type before asynchronous validation and locale changes", async () => {
    const header = deferred<string>();
    const file = pdf(() => header.promise);
    await show();
    await act(async () => chooseKind("boq"));
    await act(async () => { drop(file); chooseKind("contract"); });
    await show("project-a", "kk");
    await act(async () => header.resolve("%PDF-")); await flush();
    expect(upload).toHaveBeenCalledExactlyOnceWith("project-a", file, "boq");
    expect(container.textContent).toContain(dictionaries.kk.projects.uploaded);
  });
  it("discards an unsent file when navigating to another project", async () => {
    const header = deferred<string>();
    await show(); await act(async () => drop(pdf(() => header.promise)));
    await show("project-b");
    await act(async () => header.resolve("%PDF-")); await flush();
    expect(upload).not.toHaveBeenCalled();
    expect(container.querySelector("[data-job]")).toBeNull();
    expect(container.textContent).not.toContain(dictionaries.ru.projects.uploaded);
  });
  it("clears a completed upload receipt and local type on project navigation", async () => {
    await show(); await act(async () => chooseKind("boq"));
    await act(async () => drop(pdf())); await flush();
    expect(container.querySelector("[data-job]")).not.toBeNull();
    await show("project-b");
    expect(container.querySelector("[data-job]")).toBeNull();
    expect(container.querySelector("select")!.value).toBe("contract");
    expect(container.textContent).not.toContain(dictionaries.ru.projects.uploaded);
    await show();
    expect(container.querySelector("[data-job]")).toBeNull();
  });
  it("finishes an already sent upload in its original project without leaking its receipt", async () => {
    const response = deferred<UploadResponse>(); upload.mockReturnValueOnce(response.promise);
    const invalidations = vi.spyOn(client, "invalidateQueries");
    await show(); await act(async () => drop(pdf())); await flush();
    expect(upload).toHaveBeenCalledTimes(1);
    await show("project-b");
    await act(async () => response.resolve(receipt)); await flush();
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["documents", "project-a"] });
    expect(invalidations).not.toHaveBeenCalledWith({ queryKey: ["documents", "project-b"] });
    expect(container.querySelector("[data-job]")).toBeNull();
    expect(container.textContent).not.toContain(dictionaries.ru.projects.uploaded);
  });
  it.each(["ru", "kk"] as const)("reports a failed local file read in %s and permits another file", async (locale) => {
    // A rejection was previously unhandled by the async DOM handler.
    const header = deferred<string>();
    await show("project-a", locale);
    await act(async () => drop(pdf(() => header.promise)));
    await act(async () => header.reject(new Error("File is no longer available"))); await flush();
    expect(upload).not.toHaveBeenCalled();
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(dictionaries[locale].projects.uploadReadError);
    expect(container.querySelector<HTMLButtonElement>(".dropzone")!.disabled).toBe(false);
    await act(async () => drop(pdf())); await flush();
    expect(upload).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });
  it.each([
    ["empty", "synthetic.pdf", 0, "%PDF-"],
    ["oversize", "synthetic.pdf", 25 * 1024 * 1024 + 1, "%PDF-"],
    ["extension", "synthetic.txt", 100, "%PDF-"],
    ["signature", "synthetic.pdf", 100, "wrong"],
  ])("rejects %s files before transport and permits retry", async (_case, name, size, signature) => {
    await show();
    await act(async () => drop(pdf(async () => signature, name, size))); await flush();
    expect(upload).not.toHaveBeenCalled();
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(dictionaries.ru.projects.uploadError);
    await act(async () => drop(pdf())); await flush();
    expect(upload).toHaveBeenCalledTimes(1);
  });
  it("accepts the exact size boundary and a case-insensitive PDF extension", async () => {
    const file = pdf(async () => "%PDF-", "SYNTHETIC.PDF", 25 * 1024 * 1024);
    await show(); await act(async () => drop(file)); await flush();
    expect(upload).toHaveBeenCalledExactlyOnceWith("project-a", file, "contract");
  });
  it("translates an existing validation error when switching locale", async () => {
    await show(); await act(async () => drop(pdf(async () => "wrong"))); await flush();
    expect(container.textContent).toContain(dictionaries.ru.projects.uploadError);
    await show("project-a", "kk");
    expect(container.textContent).toContain(dictionaries.kk.projects.uploadError);
    expect(container.textContent).not.toContain(dictionaries.ru.projects.uploadError);
    expect(upload).not.toHaveBeenCalled();
  });
  it("preserves the duplicate-document link and allows an explicit new attempt", async () => {
    upload.mockRejectedValueOnce(new ApiError(409, { title: "Duplicate", status: 409, existing_id: "existing/doc" }));
    await show(); await act(async () => drop(pdf())); await flush();
    expect(container.querySelector('[role="alert"] a')?.getAttribute("href")).toBe("/analyzer?document=existing%2Fdoc");
    expect(container.textContent).not.toContain(dictionaries.ru.projects.uploaded);
    await act(async () => drop(pdf())); await flush();
    expect(upload).toHaveBeenCalledTimes(2);
    expect(container.textContent).toContain(dictionaries.ru.projects.uploaded);
  });
  it("does not automatically replay a failed POST even when global mutation retries are enabled", async () => {
    client.setDefaultOptions({ mutations: { retry: 1, retryDelay: 0 } });
    upload.mockRejectedValue(new Error("Connection lost"));
    await show(); await act(async () => drop(pdf())); await flush();
    expect(upload).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("Connection lost");
  });
});
