// @vitest-environment jsdom
import { apiErrorCopy } from "@/lib/api-error-copy";
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import type { Project } from "@/lib/api/types";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { ProjectDialog } from "./project-dialog";

const workspace = vi.hoisted(() => ({ setProjectId: vi.fn() }));
vi.mock("./providers", () => ({ useWorkspace: () => workspace }));
const receipt: Project = { id: "synthetic-project", name: "Синтетикалық жоба", description: "Synthetic only", allow_hosted_llm: false, document_count: 0, created_at: "2026-11-04T00:00:00Z" };
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
let root: Root, container: HTMLDivElement, client: QueryClient;
let create: MockInstance<typeof api.createProject>;
async function show(locale: Locale = "ru") {
  await act(async () => root.render(createElement(LocalePreview, { locale },
    createElement(QueryClientProvider, { client }, createElement(ProjectDialog)))));
}
function button(text: string) {
  const node = [...document.querySelectorAll<HTMLButtonElement>("button")].find((node) => node.textContent === text);
  if (!node) throw new Error(`Missing button: ${text}`);
  return node;
}
async function click(text: string) { await act(async () => button(text).click()); }
function nameInput() { return document.querySelector<HTMLInputElement>('input[name="name"]')!; }
function description() { return document.querySelector<HTMLTextAreaElement>('textarea[name="description"]')!; }
function submit() { document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); }); }
async function open() { await show(); await click(dictionaries.ru.projects.new); nameInput().value = receipt.name; description().value = receipt.description!; }
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("FormData", window.FormData);
  workspace.setProjectId.mockReset();
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  create = vi.spyOn(api, "createProject").mockResolvedValue(receipt);
  container = document.createElement("div"); document.body.append(container); root = createRoot(container);
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); container.remove();
  vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe("Project creation lifecycle", () => {
  it("sends only one POST for rapid submit events and locks the displayed form", async () => {
    const response = deferred<Project>(); create.mockReturnValue(response.promise);
    await open(); await act(async () => { submit(); submit(); }); await flush();
    expect(create).toHaveBeenCalledExactlyOnceWith({ name: receipt.name, description: receipt.description, allow_hosted_llm: false });
    expect(nameInput().matches(":disabled")).toBe(true);
    expect(description().matches(":disabled")).toBe(true);
    expect(document.querySelector("form")?.getAttribute("aria-busy")).toBe("true");
    await act(async () => response.resolve(receipt)); await flush();
  });
  it.each(["cancel", "close", "escape", "outside"])("cannot dismiss/reset a pending creation via %s", async (method) => {
    const response = deferred<Project>(); create.mockReturnValue(response.promise);
    await open(); await act(async () => submit()); await flush();
    await act(async () => {
      if (method === "cancel") button(dictionaries.ru.common.cancel).click();
      if (method === "close") document.querySelector<HTMLButtonElement>(`button[aria-label="${dictionaries.ru.common.close}"]`)!.click();
      if (method === "escape") document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      if (method === "outside") document.body.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
    });
    expect(document.querySelector('[role="dialog"]')).not.toBeNull();
    expect(nameInput()?.value).toBe(receipt.name);
    await act(async () => response.resolve(receipt)); await flush();
  });
  it("blocks cancellation in the same event batch as submit", async () => {
    const response = deferred<Project>(); create.mockReturnValue(response.promise);
    await open(); await act(async () => { submit(); button(dictionaries.ru.common.cancel).click(); }); await flush();
    expect(document.querySelector('[role="dialog"]')).not.toBeNull();
    await act(async () => response.resolve(receipt)); await flush();
  });
  it("stays locked through project-list refresh and immediately stores the real receipt", async () => {
    const refresh = deferred<void>(); vi.spyOn(client, "invalidateQueries").mockReturnValue(refresh.promise);
    await open(); await act(async () => submit()); await flush();
    expect(client.getQueryData<Project[]>(["projects"])).toEqual([receipt]);
    expect(client.getQueryData(["project", receipt.id])).toEqual(receipt);
    expect(nameInput().matches(":disabled")).toBe(true);
    await act(async () => submit()); await flush(); expect(create).toHaveBeenCalledTimes(1);
    expect(workspace.setProjectId).not.toHaveBeenCalled();
    await act(async () => refresh.resolve()); await flush();
    expect(workspace.setProjectId).toHaveBeenCalledExactlyOnceWith(receipt.id);
    expect(document.querySelector("form")).toBeNull();
  });
  it("does not convert a successful creation into a retryable POST when refreshing fails", async () => {
    vi.spyOn(client, "invalidateQueries").mockRejectedValue(new Error("Refresh failed"));
    await open(); await act(async () => submit()); await flush();
    expect(document.querySelector("form")).toBeNull();
    expect(workspace.setProjectId).toHaveBeenCalledExactlyOnceWith(receipt.id);
    expect(client.getQueryData<Project[]>(["projects"])).toEqual([receipt]);
    expect(create).toHaveBeenCalledTimes(1);
  });
  it("keeps other projects and avoids duplicate cache entries after an older list refresh", async () => {
    const other = { ...receipt, id: "other" };
    client.setQueryData(["projects"], [other, receipt]);
    vi.spyOn(client, "invalidateQueries").mockImplementation(async () => { client.setQueryData(["projects"], [other]); });
    await open(); await act(async () => submit()); await flush();
    expect(client.getQueryData<Project[]>(["projects"])).toEqual([receipt, other]);
  });
  it("preserves a fresher server row rather than replacing its count with the creation receipt", async () => {
    const fresh = { ...receipt, document_count: 1 };
    vi.spyOn(client, "invalidateQueries").mockImplementation(async () => { client.setQueryData(["projects"], [fresh]); });
    await open(); await act(async () => submit()); await flush();
    expect(client.getQueryData<Project[]>(["projects"])).toEqual([fresh]);
  });
  it.each(["ru", "kk"] as const)("retains a failed draft and permits one explicit retry in %s", async (locale) => {
    create.mockRejectedValueOnce(new ApiError(422, { status: 422, title: "Synthetic validation error" }));
    await open(); await act(async () => submit()); await flush(); await show(locale);
    expect(nameInput().value).toBe(receipt.name); expect(description().value).toBe(receipt.description);
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(apiErrorCopy({ status: 422, title: "Synthetic validation error" }, locale));
    expect(nameInput().matches(":disabled")).toBe(false);
    await click(dictionaries[locale].common.create); await flush();
    expect(create).toHaveBeenCalledTimes(2); expect(document.querySelector("form")).toBeNull();
  });
  it("does not automatically retry a failed POST despite global mutation defaults", async () => {
    client.setDefaultOptions({ mutations: { retry: 1, retryDelay: 0 } }); create.mockRejectedValue(new Error("Connection lost"));
    await open(); await act(async () => submit()); await flush(); expect(create).toHaveBeenCalledTimes(1);
  });
  it("clears stale errors and abandoned drafts when deliberately reopened", async () => {
    create.mockRejectedValueOnce(new Error("Synthetic failure"));
    await open(); await act(async () => submit()); await flush(); await click(dictionaries.ru.common.cancel);
    await click(dictionaries.ru.projects.new);
    expect(document.querySelector('[role="alert"]')).toBeNull();
    expect(nameInput().value).toBe(""); expect(description().value).toBe("");
  });
  it("preserves the form across a locale change while a request is pending", async () => {
    const response = deferred<Project>(); create.mockReturnValue(response.promise);
    await open(); await act(async () => submit()); await flush(); await show("kk");
    expect(nameInput().value).toBe(receipt.name); expect(nameInput().matches(":disabled")).toBe(true);
    expect(button(dictionaries.kk.common.cancel).disabled).toBe(true);
    await act(async () => response.resolve(receipt)); await flush(); expect(create).toHaveBeenCalledTimes(1);
  });
  it.each(["", "   ", "\t"])("rejects an invalid name %j without any POST", async (name) => {
    await open(); nameInput().value = name; await act(async () => submit()); await flush();
    expect(create).not.toHaveBeenCalled(); expect(document.querySelector("form")).not.toBeNull();
  });
  it("trims values and stores an optional empty description without enabling hosted models", async () => {
    await open(); nameInput().value = `  ${receipt.name}  `; description().value = "   ";
    await act(async () => submit()); await flush();
    expect(create).toHaveBeenCalledExactlyOnceWith({ name: receipt.name, description: "", allow_hosted_llm: false });
  });
  it("refreshes the created project without changing a workspace after navigation", async () => {
    const response = deferred<Project>(); create.mockReturnValue(response.promise);
    await open(); await act(async () => submit()); await flush();
    await act(async () => root.render(null));
    await act(async () => response.resolve(receipt)); await flush();
    expect(client.getQueryData<Project[]>(["projects"])).toEqual([receipt]);
    expect(workspace.setProjectId).not.toHaveBeenCalled();
  });
  it("does not let an old completion close or select over a newly mounted dialog", async () => {
    const response = deferred<Project>(); create.mockReturnValueOnce(response.promise);
    await open(); await act(async () => submit()); await flush(); await act(async () => root.render(null));
    await open(); nameInput().value = "Another synthetic draft";
    await act(async () => response.resolve(receipt)); await flush();
    expect(nameInput()?.value).toBe("Another synthetic draft"); expect(workspace.setProjectId).not.toHaveBeenCalled();
  });
});
