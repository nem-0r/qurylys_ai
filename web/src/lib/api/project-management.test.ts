import { afterEach, beforeEach, expect, it, vi } from "vitest";

beforeEach(() => vi.resetModules());
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });
it("retains archive filters across keyset pages and sends partial patches and explicit archive actions", async () => {
  vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ items: [{ id: "a" }], next_cursor: "next page" })))
    .mockResolvedValueOnce(new Response(JSON.stringify({ items: [{ id: "b" }], next_cursor: null })))
    .mockImplementation(async () => new Response(JSON.stringify({ id: "a" })));
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("./client");
  expect(await api.listProjects("archived")).toEqual([{ id: "a" }, { id: "b" }]);
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/projects?archived=archived&limit=50");
  expect(fetch.mock.calls[1][0]).toBe("/api/v1/projects?archived=archived&limit=50&cursor=next%20page");
  await api.updateProject("a/b", { description: null });
  expect(fetch.mock.calls[2][0]).toBe("/api/v1/projects/a%2Fb");
  expect(fetch.mock.calls[2][1]).toMatchObject({ method: "PATCH", body: '{"description":null}' });
  await api.archiveProject("a", true); await api.archiveProject("a", false);
  expect(fetch.mock.calls[3][0]).toBe("/api/v1/projects/a/archive");
  expect(fetch.mock.calls[4][0]).toBe("/api/v1/projects/a/restore");
});
it("keeps synthetic management entirely in mock state", async () => {
  vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
  const network = vi.fn(); vi.stubGlobal("fetch", network);
  const { api } = await import("./client");
  const original = await api.project("demo-project");
  expect((await api.updateProject(original.id, { name: "Renamed synthetic" })).allow_hosted_llm).toBe(false);
  expect((await api.archiveProject(original.id, true)).archived_at).toBeTruthy();
  expect(await api.projects()).toEqual([]);
  expect((await api.listProjects("archived")).map((p) => p.id)).toEqual([original.id]);
  expect((await api.archiveProject(original.id, false)).archived_at).toBeNull();
  expect((await api.projects())[0].name).toBe("Renamed synthetic");
  expect(network).not.toHaveBeenCalled();
});
