// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { ComponentBoundary } from "./component-boundary";

it("keeps the workspace alive after a viewer crash and retries only that viewer", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const logged = vi.spyOn(console, "error").mockImplementation(() => {});
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  let crash = true;
  function Viewer() { if (crash) throw new Error("Synthetic PDF crash"); return createElement("p", null, "PDF restored"); }
  try {
    await act(async () => root.render(createElement("main", null, createElement("p", null, "Workspace"), createElement(ComponentBoundary, null, createElement(Viewer)))));
    expect(host.textContent).toContain("Workspace");
    expect(host.querySelector('[role="alert"]')).not.toBeNull();
    expect(host.textContent).not.toContain("Synthetic PDF crash");
    crash = false;
    await act(async () => host.querySelector("button")!.click());
    expect(host.textContent).toContain("PDF restored");
    expect(host.textContent).toContain("Workspace");
  } finally {
    await act(async () => root.unmount()); host.remove(); logged.mockRestore(); vi.unstubAllGlobals();
  }
});
