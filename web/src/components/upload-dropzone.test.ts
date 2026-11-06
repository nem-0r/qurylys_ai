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
async function select(file: File) {
  const event = new Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { files: [file] } });
  await act(async () => container.querySelector(".dropzone")!.dispatchEvent(event));
}
function send() { container.querySelector<HTMLButtonElement>(".upload-selection button")!.click(); }
async function submit() { await act(async () => send()); await flush(); }
async function chooseKind(kind: string) {
  await act(async () => {
    const select = container.querySelector("select")!;
    select.value = kind;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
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
  it("lets the user change document type after selection before sending", async () => {
    const file = pdf(); await show(); await select(file);
    expect(upload).not.toHaveBeenCalled();
    expect(container.textContent).toContain(file.name);
    await chooseKind("boq"); await submit();
    expect(upload).toHaveBeenCalledExactlyOnceWith("project-a", file, "boq", expect.any(String), expect.objectContaining({ onProgress: expect.any(Function) }));
    expect(container.textContent).not.toContain("Файл принят.");
    expect(container.textContent).not.toContain("Ожидает обработки");
  });
  it("blocks all upload controls and duplicate clicks during asynchronous validation", async () => {
    const header = deferred<string>(); await show(); await select(pdf(() => header.promise));
    await act(async () => { send(); send(); }); await flush();
    expect(container.querySelector<HTMLButtonElement>(".dropzone")!.disabled).toBe(true);
    expect(container.querySelector<HTMLSelectElement>("select")!.disabled).toBe(true);
    expect(container.querySelector<HTMLInputElement>('input[type="file"]')!.disabled).toBe(true);
    expect(container.querySelector(".upload-panel")!.getAttribute("aria-busy")).toBe("true");
    expect(upload).not.toHaveBeenCalled();
    await act(async () => header.resolve("%PDF-")); await flush();
    expect(upload).toHaveBeenCalledTimes(1);
  });
  it("does not accept another drop while a network request is pending", async () => {
    const response = deferred<UploadResponse>(); upload.mockReturnValueOnce(response.promise);
    const first = pdf(), ignored = pdf(); await show(); await select(first); await submit();
    await select(ignored);
    expect(upload).toHaveBeenCalledTimes(1); expect(ignored.slice).not.toHaveBeenCalled();
    await act(async () => response.resolve(receipt)); await flush();
    expect(container.querySelector<HTMLButtonElement>(".dropzone")!.disabled).toBe(false);
  });
  it("reuses one action key on explicit retry after a lost response", async () => {
    upload.mockRejectedValueOnce(new Error("Connection lost"));
    const file = pdf(); await show(); await select(file); await submit();
    const key = upload.mock.calls[0][3]; expect(key).toMatch(/^[0-9a-f-]{36}$/);
    expect(upload).toHaveBeenCalledTimes(1);
    await submit();
    expect(upload.mock.calls[1][3]).toBe(key);
  });
  it("uses a new key after selecting another file or changing the request type", async () => {
    upload.mockRejectedValue(new Error("Connection lost"));
    await show(); await select(pdf()); await submit(); const key1 = upload.mock.calls[0][3];
    await chooseKind("boq"); await submit(); const key2 = upload.mock.calls[1][3];
    await select(pdf()); await submit(); const key3 = upload.mock.calls[2][3];
    expect(new Set([key1, key2, key3]).size).toBe(3);
  });
  it("keeps the action key and selected file across locale changes", async () => {
    const file = pdf(); upload.mockRejectedValueOnce(new Error("Connection lost"));
    await show(); await select(file); await submit(); const key = upload.mock.calls[0][3];
    await show("project-a", "kk"); await submit(); expect(upload.mock.calls[1][3]).toBe(key);
    expect(container.textContent).not.toContain("Файл қабылданды.");
  });
  it("shows real byte progress and distinguishes transfer completion from server response", async () => {
    const response = deferred<UploadResponse>(); upload.mockReturnValueOnce(response.promise);
    await show(); await select(pdf()); await submit();
    const onProgress = upload.mock.calls[0][4]!.onProgress;
    await act(async () => onProgress({ loaded: 50, total: 100, percent: 50 }));
    expect(container.querySelector("progress")!.value).toBe(50);
    expect(container.textContent).toContain("50%");
    await act(async () => onProgress({ loaded: 100, total: 100, percent: 100 }));
    expect(container.textContent).toContain("Ожидаем ответ сервера");
    expect(container.querySelector("[data-job]")).toBeNull();
    await act(async () => response.resolve(receipt)); await flush();
    expect(container.querySelector("progress")).toBeNull();
  });
  it("discards an unsent file when navigating to another project", async () => {
    const header = deferred<string>(); await show(); await select(pdf(() => header.promise)); await submit();
    await show("project-b"); await act(async () => header.resolve("%PDF-")); await flush();
    expect(upload).not.toHaveBeenCalled(); expect(container.querySelector("[data-job]")).toBeNull();
  });
  it("clears selection, type and receipts on project navigation", async () => {
    await show(); await chooseKind("boq"); await select(pdf()); await submit();
    expect(container.querySelector("[data-job]")).not.toBeNull();
    await show("project-b"); expect(container.querySelector("[data-job]")).toBeNull();
    expect(container.querySelector("select")!.value).toBe("contract");
    expect(container.querySelector(".upload-selection")).toBeNull();
  });
  it("settles a sent upload in its original project without leaking its receipt", async () => {
    const response = deferred<UploadResponse>(); upload.mockReturnValueOnce(response.promise);
    const invalidations = vi.spyOn(client, "invalidateQueries");
    await show(); await select(pdf()); await submit(); await show("project-b");
    await act(async () => response.resolve(receipt)); await flush();
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["documents", "project-a"] });
    expect(invalidations).not.toHaveBeenCalledWith({ queryKey: ["documents", "project-b"] });
    expect(container.querySelector("[data-job]")).toBeNull();
  });
  it.each(["ru", "kk"] as const)("reports failed local reads in %s and allows replacement", async (locale) => {
    await show("project-a", locale); await select(pdf(async () => { throw new Error("File unavailable"); })); await submit();
    expect(upload).not.toHaveBeenCalled();
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(dictionaries[locale].projects.uploadReadError);
    await select(pdf()); await submit(); expect(upload).toHaveBeenCalledTimes(1);
  });
  it.each([
    ["empty", "synthetic.pdf", 0, "%PDF-"], ["oversize", "synthetic.pdf", 25 * 1024 * 1024 + 1, "%PDF-"],
    ["extension", "synthetic.txt", 100, "%PDF-"], ["signature", "synthetic.pdf", 100, "wrong"],
  ])("rejects %s before transport and permits replacement", async (_case, name, size, signature) => {
    await show(); await select(pdf(async () => signature, name, size)); await submit();
    expect(upload).not.toHaveBeenCalled();
    expect(container.querySelector('[role="alert"]')?.textContent).toContain(dictionaries.ru.projects.uploadError);
    await select(pdf()); await submit(); expect(upload).toHaveBeenCalledTimes(1);
  });
  it("accepts exact size boundary and case-insensitive extension", async () => {
    await show(); await select(pdf(async () => "%PDF-", "SYNTHETIC.PDF", 25 * 1024 * 1024)); await submit();
    expect(upload).toHaveBeenCalledTimes(1);
  });
  it("keeps a duplicate link and never automatically replays a failed POST", async () => {
    client.setDefaultOptions({ mutations: { retry: 1, retryDelay: 0 } });
    upload.mockRejectedValue(new ApiError(409, { title: "Duplicate", status: 409, existing_id: "existing/doc" }));
    await show(); await select(pdf()); await submit();
    expect(upload).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[role="alert"] a')?.getAttribute("href")).toBe("/analyzer?document=existing%2Fdoc");
  });
});
