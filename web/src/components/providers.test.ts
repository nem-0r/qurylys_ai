// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import { Providers, useWorkspace } from "./providers";
import { setProjectSelection } from "@/lib/project-store";

let root: Root, host: HTMLDivElement;
const seen: string[] = [];
function Consumer() {
  const workspace = useWorkspace();
  seen.push(workspace.projectId);
  return createElement("button", { onClick: () => workspace.setProjectId("older") }, workspace.projectId);
}
async function show() {
  await act(async () => root.render(createElement(Providers, null, createElement(Consumer))));
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 30)); });
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear(); setProjectSelection(""); seen.length = 0;
  vi.spyOn(api, "projects").mockResolvedValue(["newest", "older"].map((id) => ({ id, name: id, description: "", document_count: 0, created_at: "2026-11-04", allow_hosted_llm: false })));
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
it("restores the selected project without exposing the newest project during loading", async () => {
  localStorage.setItem("qurylys-project", "older");
  await show();
  expect(host.textContent).toBe("older"); expect(seen).not.toContain("newest");
});
it("persists a user selection across provider remounts", async () => {
  await show(); expect(host.textContent).toBe("newest");
  await act(async () => host.querySelector("button")!.click());
  expect(localStorage.getItem("qurylys-project")).toBe("older");
  await act(async () => root.unmount()); root = createRoot(host); seen.length = 0;
  await show(); expect(host.textContent).toBe("older"); expect(seen).not.toContain("newest");
});
it("falls back when a stored project no longer exists", async () => {
  localStorage.setItem("qurylys-project", "deleted"); await show();
  expect(host.textContent).toBe("newest");
});
it("updates the selection after another tab changes storage", async () => {
  await show();
  await act(async () => {
    localStorage.setItem("qurylys-project", "older");
    window.dispatchEvent(new StorageEvent("storage", { key: "qurylys-project", newValue: "older" }));
  });
  expect(host.textContent).toBe("older");
});
it("allows switching when browser storage is unavailable", async () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied"); });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("denied"); });
  await show(); await act(async () => host.querySelector("button")!.click());
  expect(host.textContent).toBe("older");
});
it("uses the new selection when storage can be read but writes exceed quota", async () => {
  localStorage.setItem("qurylys-project", "newest");
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
  await show(); await act(async () => host.querySelector("button")!.click());
  expect(host.textContent).toBe("older");
});
