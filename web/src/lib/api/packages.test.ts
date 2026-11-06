import { afterEach, expect, it, vi } from "vitest";
import { packagesApi } from "./packages";
import { USE_MOCKS } from "./client";
afterEach(() => vi.unstubAllGlobals());
it.skipIf(USE_MOCKS)("keeps project/report/row identifiers fenced in same-origin paths and sends expected sequence", async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ id: "result" })); vi.stubGlobal("fetch", fetch);
  await packagesApi.decide("p/a", "run/b", "row/c", { action: "confirm", expected_seq: 3 });
  expect(fetch).toHaveBeenCalledWith("/api/v1/projects/p%2Fa/package-runs/run%2Fb/rows/row%2Fc/decisions", expect.objectContaining({ method: "POST", body: JSON.stringify({ action: "confirm", expected_seq: 3 }), credentials: "same-origin" }));
});
it.skipIf(USE_MOCKS)("loads every checklist cursor page and creates a derived version without replacing its parent", async () => {
  const fetch = vi.fn().mockResolvedValueOnce(Response.json({ items: [{ id: "v1" }], next_cursor: "next/a" })).mockResolvedValueOnce(Response.json({ items: [{ id: "v2" }], next_cursor: null })).mockResolvedValueOnce(Response.json({ id: "v3" })); vi.stubGlobal("fetch", fetch);
  expect(await packagesApi.templates("p")).toEqual([{ id: "v1" }, { id: "v2" }]);
  expect(fetch.mock.calls[1][0]).toContain("cursor=next%2Fa");
  await packagesApi.createTemplate("p", { name: "User list", source: null, items: [{ kind: "contract", label: "Contract", min_count: 1 }] }, "v2");
  expect(fetch.mock.calls[2][0]).toBe("/api/v1/projects/p/package-templates/v2/versions");
});


it.runIf(USE_MOCKS)("never sends package writes from mock mode to the live backend", async () => {
  const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
  await expect(packagesApi.start("p", null)).rejects.toThrow("Package checks require the real local API");
  expect(fetch).not.toHaveBeenCalled();
});
