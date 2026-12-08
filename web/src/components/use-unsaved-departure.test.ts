// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useUnsavedDeparture } from "./use-unsaved-departure";
import { annotationCopy } from "@/lib/annotation-copy";

let root: Root;
let host: HTMLDivElement;
function Guard({ dirty, message }: { dirty: boolean; message: string }) {
  useUnsavedDeparture(dirty, message);
  return null;
}
async function render(message: string, first = true, second = true) {
  await act(async () => root.render(createElement("div", null,
    createElement(Guard, { key: "workspace", dirty: first, message }),
    createElement("section", { hidden: true }, createElement(Guard, { key: "disputes", dirty: second, message })),
    createElement("a", { href: "/projects" }, "Leave"))));
}
function navigate() {
  const anchor = host.querySelector("a")!;
  // Observe permission before suppressing jsdom's unsupported native navigation.
  let blocked: boolean | undefined;
  anchor.addEventListener("click", (event) => {
    blocked = event.defaultPrevented;
    event.preventDefault();
  }, { once: true });
  const event = new MouseEvent("click", { bubbles: true, cancelable: true });
  anchor.dispatchEvent(event);
  return blocked ?? event.defaultPrevented;
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div"); document.body.append(host);
  root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount()); host.remove();
  vi.restoreAllMocks(); vi.unstubAllGlobals();
});
it.each(["ru", "kk"] as const)("confirms once when visible and retained hidden panels are dirty (%s)", async (locale) => {
  const message = annotationCopy(locale).leaveUnsaved;
  await render(message);
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(true).mockReturnValue(false);
  expect(navigate()).toBe(false);
  expect(confirm).toHaveBeenCalledExactlyOnceWith(message);
  // A new attempt must ask again; approval applies only to the original click.
  expect(navigate()).toBe(true);
  expect(confirm).toHaveBeenCalledTimes(2);
});
it("keeps the remaining dirty panel protected after the other panel is saved", async () => {
  await render("Unsaved");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  await render("Unsaved", false, true);
  expect(navigate()).toBe(false);
  expect(confirm).toHaveBeenCalledOnce();
  const unload = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(unload);
  expect(unload.defaultPrevented).toBe(true);
  await render("Unsaved", false, false);
  const cleanUnload = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(cleanUnload);
  expect(cleanUnload.defaultPrevented).toBe(false);
  navigate();
  expect(confirm).toHaveBeenCalledOnce();
});
it("a denied departure does not invoke another panel confirmation", async () => {
  await render("Unsaved");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  expect(navigate()).toBe(true);
  expect(confirm).toHaveBeenCalledOnce();
});

function historyEvent(overrides: Record<string, unknown> = {}, cancelable = true) {
  const event = new Event("navigate", { cancelable });
  Object.assign(event, {
    navigationType: "traverse",
    destination: { url: new URL("/projects", location.href).href, sameDocument: true },
    ...overrides,
  });
  return event;
}

it.each(["ru", "kk"] as const)("protects cancellable SPA Back/Forward once per attempt (%s)", async (locale) => {
  const navigation = new EventTarget();
  vi.stubGlobal("navigation", navigation);
  const message = annotationCopy(locale).leaveUnsaved;
  await render(message);
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  const denied = historyEvent();
  navigation.dispatchEvent(denied);
  expect(denied.defaultPrevented).toBe(true);
  expect(confirm).toHaveBeenCalledExactlyOnceWith(message);
  const approved = historyEvent();
  navigation.dispatchEvent(approved);
  expect(approved.defaultPrevented).toBe(false);
  expect(confirm).toHaveBeenCalledTimes(2);
  // Approval cannot release the draft for an unrelated later traversal.
  confirm.mockReturnValue(false);
  const later = historyEvent();
  navigation.dispatchEvent(later);
  expect(later.defaultPrevented).toBe(true);
  expect(confirm).toHaveBeenCalledTimes(3);
});

it("releases history protection only after all dirty guards are clean", async () => {
  const navigation = new EventTarget();
  vi.stubGlobal("navigation", navigation);
  await render("Unsaved");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  await render("Unsaved", false, true);
  const blocked = historyEvent(); navigation.dispatchEvent(blocked);
  expect(blocked.defaultPrevented).toBe(true);
  await render("Unsaved", false, false);
  const clean = historyEvent(); navigation.dispatchEvent(clean);
  expect(clean.defaultPrevented).toBe(false);
  expect(confirm).toHaveBeenCalledOnce();
});
it("removes the history listener when the guard unmounts", async () => {
  const navigation = new EventTarget();
  vi.stubGlobal("navigation", navigation);
  await render("Unsaved");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  await act(async () => root.render(null));
  const event = historyEvent(); navigation.dispatchEvent(event);
  expect(event.defaultPrevented).toBe(false);
  expect(confirm).not.toHaveBeenCalled();
});
it("does not prompt for unpreventable, native, fragment, router or already-blocked navigations", async () => {
  const navigation = new EventTarget();
  vi.stubGlobal("navigation", navigation);
  await render("Unsaved");
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const events = [
    historyEvent({}, false),
    historyEvent({ navigationType: "push" }),
    historyEvent({ navigationType: "replace" }),
    historyEvent({ navigationType: "reload" }),
    historyEvent({ destination: { url: new URL("/projects", location.href).href, sameDocument: false } }),
    historyEvent({ destination: { url: new URL("#evidence", location.href).href, sameDocument: true } }),
    historyEvent({ destination: { url: "https://example.org/projects", sameDocument: true } }),
    historyEvent(),
  ];
  events[events.length - 1].preventDefault();
  for (const event of events) navigation.dispatchEvent(event);
  expect(confirm).not.toHaveBeenCalled();
  // Query changes may identify a different task or document, so remain guarded.
  const query = historyEvent({ destination: { url: new URL("?document=other", location.href).href, sameDocument: true } });
  navigation.dispatchEvent(query);
  expect(query.defaultPrevented).toBe(true);
  expect(confirm).toHaveBeenCalledOnce();
});
