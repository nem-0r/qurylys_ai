import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Finding, FindingsPage, ValidationRun } from "./types";

beforeEach(() => vi.resetModules());
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

const run: ValidationRun = {
  id: "run-a", project_id: "p", status: "completed", rules_version: "v1", counts: null,
  error: null, created_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:00:01Z",
};
const page = (items: Finding[] = [], next_cursor: string | null = null): FindingsPage => ({
  items, next_cursor, run, counts: { total: 51, by_category: { missing: 51 }, by_severity: { warning: 51 }, by_status: { open: 51 } },
});
async function live() {
  vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
  vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001");
  return await import("./client");
}

describe("validation live transport", () => {
  it("encodes whole-run filters with a pinned cursor and cancellation", async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json(page())); vi.stubGlobal("fetch", fetch);
    const { api } = await live(); const signal = new AbortController().signal;
    await api.findingsPage("p/a", { run_id: "run-a", cursor: "a+/=", category: "missing", severity: "warning", status: "open" }, signal);
    const params = new URL(fetch.mock.calls[0][0], "http://web.test").searchParams;
    expect(Object.fromEntries(params)).toEqual({ limit: "50", run_id: "run-a", cursor: "a+/=", category: "missing", severity: "warning", status: "open" });
    expect(fetch.mock.calls[0][1].signal).toBe(signal);
  });
  it("cancels finding detail transport and rejects a late uncancellable response", async () => {
    const controller = new AbortController();
    const fetch = vi.fn().mockImplementation(() => {
      controller.abort();
      return Promise.resolve(Response.json({ id: "f" }));
    });
    vi.stubGlobal("fetch", fetch);
    const { api } = await live();
    await expect(api.finding("f", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
    expect(fetch.mock.calls[0][1].signal).toBe(controller.signal);
    await expect(api.finding("f", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("loads every page and pins the first run, retaining full-run counts", async () => {
    const firstItems = Array.from({ length: 50 }, (_, i) => ({ id: String(i) }) as Finding);
    const fetch = vi.fn().mockResolvedValueOnce(Response.json(page(firstItems, "a+/=")))
      .mockResolvedValueOnce(Response.json(page([{ id: "50" } as Finding])));
    vi.stubGlobal("fetch", fetch);
    const { api } = await live();
    const result = await api.findings("p/a");
    expect(result.items).toHaveLength(51);
    expect(result.counts.total).toBe(51);
    expect(result.next_cursor).toBeNull();
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/projects/p%2Fa/findings?limit=50");
    const next = new URL(fetch.mock.calls[1][0], "http://web.test");
    expect(next.searchParams.get("cursor")).toBe("a+/=");
    expect(next.searchParams.get("run_id")).toBe("run-a");
  });
  it("does not start a request with an already aborted signal", async () => {
    const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
    const { api } = await live(); const controller = new AbortController(); controller.abort();
    await expect(api.findings("p", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
    expect(fetch).not.toHaveBeenCalled();
  });
  it("aborts an in-flight later page and never requests the remaining pages", async () => {
    const controller = new AbortController();
    const fetch = vi.fn().mockResolvedValueOnce(Response.json(page([], "next")))
      .mockImplementationOnce((_url, init: RequestInit) => new Promise((_resolve, reject) => {
        init.signal!.addEventListener("abort", () => reject(init.signal!.reason), { once: true });
      }));
    vi.stubGlobal("fetch", fetch); const { api } = await live();
    const pending = api.findings("p", controller.signal);
    const rejected = expect(pending).rejects.toMatchObject({ name: "AbortError" });
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    controller.abort(); await rejected;
    expect(fetch.mock.calls.every((call) => call[1].signal === controller.signal)).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("stops between pages even when a transport ignores cancellation", async () => {
    const controller = new AbortController();
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => {
      controller.abort(); return Promise.resolve(Response.json(page([], "next")));
    }));
    const { api } = await live();
    await expect(api.findings("p", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("rejects a repeated cursor instead of looping forever", async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json(page([], "same"))));
    vi.stubGlobal("fetch", fetch);
    const { api } = await live();
    await expect(api.findings("p")).rejects.toThrow("Invalid findings pagination");
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("rejects mismatched run pages", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(Response.json(page([], "next")))
      .mockResolvedValueOnce(Response.json({ ...page(), run: { ...run, id: "run-b" } })));
    const { api } = await live();
    await expect(api.findings("p")).rejects.toThrow("Validation run changed");
  });
  it("keeps no-run distinct from a completed empty run", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ ...page(), counts: { total: 0 }, run: null })));
    const { api } = await live();
    expect((await api.findings("p")).run).toBeNull();
  });
  it("posts a validation, gets detail/history and patches the expected version", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json(run, { status: 201 }))
      .mockResolvedValueOnce(Response.json({ id: "f", events: [] }))
      .mockResolvedValueOnce(Response.json({ id: "f", version: 4 }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await live();
    expect((await api.validate("p/a")).id).toBe(run.id);
    expect(fetch.mock.calls[0]).toEqual(["/api/v1/projects/p%2Fa/validate", expect.objectContaining({ method: "POST" })]);
    expect((await api.finding("f/a")).events).toEqual([]);
    expect(fetch.mock.calls[1][0]).toBe("/api/v1/findings/f%2Fa");
    const input = { status: "dismissed" as const, expected_version: 3, comment: "Проверено" };
    await api.updateFinding("f/a", input);
    expect(fetch.mock.calls[2]).toEqual(["/api/v1/findings/f%2Fa", expect.objectContaining({ method: "PATCH", body: JSON.stringify(input) })]);
  });
  it("does not retry or substitute mocks on a stale-version response", async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json({ title: "Finding conflict", detail: "Changed", type: "https://qurylys.local/errors/finding-conflict" }, { status: 409 }));
    vi.stubGlobal("fetch", fetch);
    const { api, ApiError } = await live();
    await expect(api.updateFinding("f", { status: "confirmed", expected_version: 1 })).rejects.toBeInstanceOf(ApiError);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("validation demo lifecycle", () => {
  it("filters mock results while retaining full snapshot counts", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true"); const { api } = await import("./client");
    const first = await api.findingsPage("demo-project");
    const empty = await api.findingsPage("demo-project", { run_id: first.run!.id, severity: "error" });
    expect(empty.items).toEqual([]); expect(empty.next_cursor).toBeNull(); expect(empty.counts).toEqual(first.counts);
    const matched = await api.findingsPage("demo-project", { category: "missing", severity: "warning", status: "open" });
    expect(matched.items).toHaveLength(1); expect(matched.counts.total).toBe(1);
  });
  async function mock() {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    return (await import("./client")).api;
  }
  it("honors cancellation in mock mode", async () => {
    const api = await mock(); const controller = new AbortController(); controller.abort();
    await expect(api.findings("demo-project", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
    await expect(api.finding("finding-demo", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
    const detail = new AbortController(); const pendingDetail = api.finding("finding-demo", detail.signal);
    detail.abort(); await expect(pendingDetail).rejects.toMatchObject({ name: "AbortError" });
    const active = new AbortController(); const pending = api.findings("demo-project", active.signal);
    active.abort(); await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });
  it("records only actual review actions, rejects stale writes, and preserves snapshots", async () => {
    const api = await mock();
    const original = await api.finding("finding-demo");
    expect(original.events).toEqual([]);
    const confirmed = await api.updateFinding(original.id, { status: "confirmed", expected_version: 1, comment: "Проверено" });
    expect(confirmed.version).toBe(2);
    expect(confirmed.events?.map((e) => [e.from_status, e.to_status, e.comment])).toEqual([["open", "confirmed", "Проверено"]]);
    await expect(api.updateFinding(original.id, { status: "dismissed", expected_version: 1 })).rejects.toMatchObject({ status: 409 });
    expect((await api.finding(original.id)).events).toHaveLength(1);
    expect(original.status).toBe("open");
    const newRun = await api.validate("demo-project");
    const latest = await api.findings("demo-project");
    expect(latest.run?.id).toBe(newRun.id);
    expect(latest.items[0].status).toBe("confirmed");
    expect(latest.items[0].previous_finding_id).toBe(original.id);
    expect((await api.finding(latest.items[0].id)).events).toEqual([]);
    await expect(api.updateFinding(original.id, { status: "open", expected_version: 2 })).rejects.toMatchObject({ status: 409 });
    expect((await api.finding(original.id)).status).toBe("confirmed");
  });
  it("isolates projects and never creates findings for new uploads", async () => {
    const api = await mock();
    const project = await api.createProject({ name: "Empty", description: null });
    expect((await api.findings(project.id)).run).toBeNull();
    await api.validate(project.id);
    expect((await api.findings(project.id)).items).toEqual([]);
    expect((await api.findings("demo-project")).items).toHaveLength(1);
    await expect(api.findingsPage(project.id, { run_id: "demo-validation" })).rejects.toMatchObject({ status: 404 });
  });
});
