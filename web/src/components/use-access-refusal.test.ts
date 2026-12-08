// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import { useAccessRefusal } from "./use-access-refusal";

let root: Root, host: HTMLDivElement, client: QueryClient;
let status = 200;
const key = ["synthetic-refusal"];
async function read() {
  if (status !== 200) throw new ApiError(status, { status, type: "about:blank", title: "Synthetic read failure" });
  return "synthetic snapshot";
}
function Snapshot({ includeNotFound = true }: { includeNotFound?: boolean }) {
  const query = useQuery({ queryKey: key, queryFn: read });
  const refusal = useAccessRefusal(key, query.error, includeNotFound);
  return createElement("span", null, refusal ? `refused:${refusal.status}` : query.data ?? "pending");
}
async function show(visible = true, activeClient = client, includeNotFound = true) {
  await act(async () => root.render(createElement(QueryClientProvider, { client: activeClient }, visible ? createElement(Snapshot, { includeNotFound }) : null)));
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
}
async function refresh(nextStatus: number) {
  status = nextStatus;
  await act(async () => { await client.invalidateQueries({ queryKey: key }); });
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  status = 200;
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity, refetchOnMount: false } } });
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
});
it.each([401, 403, 404])("retains %s across remount and clears after a successful read while unmounted", async (denied) => {
  await show();
  await refresh(denied); await refresh(503);
  await show(false); await show();
  expect(host.textContent).toBe(`refused:${denied}`);
  await show(false);
  status = 200;
  await client.fetchQuery({ queryKey: key, queryFn: read, staleTime: 0 });
  await show();
  expect(host.textContent).toBe("synthetic snapshot");
});
it("does not carry refusal into another QueryClient with the same key", async () => {
  await show(); await refresh(403); await refresh(503);
  const other = new QueryClient();
  other.setQueryData(key, "separate snapshot");
  try {
    await show(false);
    await show(true, other);
    expect(host.textContent).toBe("separate snapshot");
    await show(false, other);
    await show();
    expect(host.textContent).toBe("refused:403");
  } finally { other.clear(); }
});
it("does not carry refusal to a replacement query after cache removal", async () => {
  await show(); await refresh(403); await refresh(503); await show(false);
  client.removeQueries({ queryKey: key, exact: true });
  client.setQueryData(key, "replacement snapshot");
  await show();
  expect(host.textContent).toBe("replacement snapshot");
});
it("keeps the optional not-found policy independent across observers", async () => {
  await show(); await refresh(404); await refresh(503);
  await show(true, client, false);
  expect(host.textContent).toBe("synthetic snapshot");
  await show();
  expect(host.textContent).toBe("refused:404");
});
it.each([401, 403])("shares %s refusals regardless of the optional not-found policy", async (denied) => {
  await show(); await refresh(denied); await refresh(503);
  await show(true, client, false);
  expect(host.textContent).toBe(`refused:${denied}`);
  await refresh(200);
  expect(host.textContent).toBe("synthetic snapshot");
  await show();
  expect(host.textContent).toBe("synthetic snapshot");
});
