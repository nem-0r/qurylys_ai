// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import type { Project } from "@/lib/api/types";
import { LocalePreview } from "./i18n-provider";
import { ProjectArchiveDialog, ProjectDialog, projectManagementCopy } from "./project-dialog";
import { ProjectsPage } from "./projects-page";

const workspace = vi.hoisted(() => ({ projectId: "one", setProjectId: vi.fn(), projects: [] as Project[], isPending: false, isError: false, refetch: vi.fn() }));
vi.mock("./providers", () => ({ useWorkspace: () => workspace }));
const project: Project = { id: "one", name: "Project One", description: "Original", allow_hosted_llm: false, document_count: 2, created_at: "2026-01-01T00:00:00Z", archived_at: null };
const other: Project = { ...project, id: "two", name: "Other Project" };
let host: HTMLDivElement, root: Root, client: QueryClient;
async function show(locale: "ru" | "kk", component: typeof ProjectDialog | typeof ProjectArchiveDialog, value = project) {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(component, { project: value })))));
}
async function click(text: string, dialog = false) {
  const scope = dialog ? document.querySelector('[role="dialog"]')! : document;
  const button = [...scope.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === text)!;
  expect(button).toBeTruthy();
  await act(async () => button.click());
}
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); }); }
function submit() { document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true); vi.stubGlobal("FormData", window.FormData);
  workspace.projectId = project.id; workspace.projects = [project, other]; workspace.setProjectId.mockReset();
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(["projects"], [project, other]);
  client.setQueryData(["projects", "all"], [project, other]);
  client.setQueryData(["projects", "archived"], []);
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe.each(["ru", "kk"] as const)("%s project management", (locale) => {
  it("edits only changed fields and never enables hosted models by default", async () => {
    const copy = projectManagementCopy(locale);
    const patch = vi.spyOn(api, "updateProject").mockResolvedValue({ ...project, name: "Renamed" });
    await show(locale, ProjectDialog); await click(copy.edit);
    expect(document.querySelector<HTMLInputElement>('[name="allow_hosted_llm"]')!.checked).toBe(false);
    document.querySelector<HTMLInputElement>('[name="name"]')!.value = " Renamed ";
    await act(async () => submit()); await flush();
    expect(patch).toHaveBeenCalledExactlyOnceWith(project.id, { name: "Renamed" });
    expect(workspace.setProjectId).not.toHaveBeenCalled();
    expect(client.getQueryData<Project>(["project", project.id])?.name).toBe("Renamed");
  });
  it("asks for reversible archive confirmation, then updates caches and current selection", async () => {
    const copy = projectManagementCopy(locale);
    const archived = { ...project, archived_at: "2026-11-06T00:00:00Z" };
    const request = vi.spyOn(api, "archiveProject").mockResolvedValue(archived);
    await show(locale, ProjectArchiveDialog); await click(copy.archive);
    expect(request).not.toHaveBeenCalled();
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(copy.archiveHelp);
    await click(copy.archive, true); await flush();
    expect(request).toHaveBeenCalledExactlyOnceWith(project.id, true);
    expect(workspace.setProjectId).toHaveBeenCalledExactlyOnceWith(other.id);
    expect(client.getQueryData<Project[]>(["projects"])?.map((p) => p.id)).toEqual([other.id]);
    expect(client.getQueryData<Project[]>(["projects", "archived"])).toEqual([archived]);
    expect(client.getQueryData<Project[]>(["projects", "all"])?.find((p) => p.id === project.id)?.archived_at).toBe(archived.archived_at);
  });
  it("restores archived projects without discarding the selected active project", async () => {
    const copy = projectManagementCopy(locale);
    const request = vi.spyOn(api, "archiveProject").mockResolvedValue(project);
    workspace.projectId = other.id;
    await show(locale, ProjectArchiveDialog, { ...project, archived_at: "2026-11-06T00:00:00Z" });
    await click(copy.restore); await click(copy.restore, true); await flush();
    expect(request).toHaveBeenCalledExactlyOnceWith(project.id, false);
    expect(workspace.setProjectId).not.toHaveBeenCalled();
    expect(client.getQueryData<Project[]>(["projects"])?.some((p) => p.id === project.id)).toBe(true);
  });
  it("keeps confirmation open on failure and never clears selection", async () => {
    const copy = projectManagementCopy(locale);
    vi.spyOn(api, "archiveProject").mockRejectedValue(new Error("PRIVATE server error"));
    await show(locale, ProjectArchiveDialog); await click(copy.archive); await click(copy.archive, true); await flush();
    expect(document.querySelector('[role="dialog"]')).not.toBeNull();
    expect(document.querySelector('[role="alert"]')).not.toBeNull();
    expect(document.body.textContent).not.toContain("PRIVATE");
    expect(workspace.setProjectId).not.toHaveBeenCalled();
  });
  it("loads archived visibility through the explicit filter while retaining active workspace data", async () => {
    const archived = { ...project, id: "archive", archived_at: "2026-11-06T00:00:00Z" };
    const list = vi.spyOn(api, "listProjects").mockResolvedValue([archived]);
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ProjectsPage)))));
    expect(list).not.toHaveBeenCalled();
    const select = host.querySelector("select")!;
    await act(async () => { select.value = "archived"; select.dispatchEvent(new Event("change", { bubbles: true })); }); await flush();
    expect(list).toHaveBeenCalledWith("archived");
    expect(host.textContent).toContain(projectManagementCopy(locale).restore);
    expect(workspace.projects).toEqual([project, other]);
  });
});

it("fences rapid archive clicks while pending and does not switch selection after navigation", async () => {
  let resolve!: (value: Project) => void;
  const request = vi.spyOn(api, "archiveProject").mockReturnValue(new Promise<Project>((yes) => { resolve = yes; }));
  const copy = projectManagementCopy("ru");
  await show("ru", ProjectArchiveDialog); await click(copy.archive);
  const confirm = [...document.querySelector('[role="dialog"]')!.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === copy.archive)!;
  await act(async () => { confirm.click(); confirm.click(); });
  expect(request).toHaveBeenCalledTimes(1);
  await flush();
  expect(confirm.disabled).toBe(true);
  await act(async () => root.render(null));
  await act(async () => resolve({ ...project, archived_at: "2026-11-06T00:00:00Z" })); await flush();
  expect(workspace.setProjectId).not.toHaveBeenCalled();
});


it("submits hosted permission only after an explicit checkbox change, and no-op edit sends nothing", async () => {
  const copy = projectManagementCopy("ru");
  const patch = vi.spyOn(api, "updateProject").mockResolvedValue({ ...project, allow_hosted_llm: true });
  await show("ru", ProjectDialog); await click(copy.edit);
  await act(async () => submit()); await flush();
  expect(patch).not.toHaveBeenCalled();
  await click(copy.edit);
  document.querySelector<HTMLInputElement>('[name="allow_hosted_llm"]')!.checked = true;
  await act(async () => submit()); await flush();
  expect(patch).toHaveBeenCalledExactlyOnceWith(project.id, { allow_hosted_llm: true });
});
