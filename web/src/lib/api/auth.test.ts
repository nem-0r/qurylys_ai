import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
  vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001");
  vi.stubEnv("NEXT_PUBLIC_API_TOKEN", "synthetic-test-token");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("optional bearer authentication", () => {
  it("authenticates every paginated request, JSON mutation, chat and research operation", async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json({ items: [], next_cursor: "next" }))
      .mockResolvedValueOnce(Response.json({ items: [], next_cursor: null }))
      .mockImplementation(() => Promise.resolve(Response.json({ id: "result" })));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const { researchApi } = await import("./research");
    await api.projects();
    await api.createProject({ name: "Synthetic", description: null });
    await api.review("doc", "field", { action: "approve", expected_seq: 0 });
    await api.chat("project", { message: "Synthetic question" });
    await api.updateFinding("finding", { status: "confirmed", expected_version: 1 });
    await researchApi.experiment("experiment");
    await researchApi.control("run", "pause");
    expect(fetch).toHaveBeenCalledTimes(8);
    for (const [url, init] of fetch.mock.calls) {
      expect(new URL(url).origin).toBe("http://localhost:8001");
      expect(url).not.toContain("synthetic-test-token");
      expect(init.headers.get("Authorization")).toBe("Bearer synthetic-test-token");
      expect(init.headers.get("Content-Type")).toBe("application/json");
      expect(init.redirect).toBe("error");
    }
  });
  it("preserves multipart boundary generation and idempotency alongside authorization", async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json({ id: "uploaded" }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    await api.upload("project", new File(["%PDF-synthetic"], "synthetic.pdf"), "contract", "action-id");
    const init = fetch.mock.calls[0][1];
    expect(init.headers.get("Authorization")).toBe("Bearer synthetic-test-token");
    expect(init.headers.get("Idempotency-Key")).toBe("action-id");
    expect(init.headers.has("Content-Type")).toBe(false);
    expect(init.body.get("doc_type")).toBe("contract");
  });
  it.each([undefined, ""])("keeps open local API working with token %s", async (token) => {
    vi.stubEnv("NEXT_PUBLIC_API_TOKEN", token);
    const fetch = vi.fn().mockResolvedValue(Response.json({ id: "project" }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    await api.project("project");
    expect(fetch.mock.calls[0][1].headers.has("Authorization")).toBe(false);
  });
  it("downloads protected binary originals with cancellation and an encoded server URL", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("%PDF-synthetic", { headers: { "Content-Type": "application/pdf" } }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const controller = new AbortController();
    const blob = await api.original({ id: "doc/a", file_url: "https://untrusted.test/file" }, controller.signal);
    expect(await blob.text()).toBe("%PDF-synthetic");
    expect(blob.type).toBe("application/pdf");
    expect(fetch.mock.calls[0][0]).toBe("http://localhost:8001/api/v1/documents/doc%2Fa/file");
    expect(fetch.mock.calls[0][1].signal).toBe(controller.signal);
    expect(fetch.mock.calls[0][1].headers.get("Authorization")).toBe("Bearer synthetic-test-token");
  });
  it("surfaces 401 from JSON, research and binary transports without fallback", async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({ title: "Authentication required", detail: "Missing or invalid bearer token" }, { status: 401 })));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const { researchApi } = await import("./research");
    for (const operation of [() => api.projects(), () => researchApi.experiments(), () => api.original({ id: "doc" })]) {
      await expect(operation()).rejects.toMatchObject({ status: 401, problem: { title: "Authentication required" } });
    }
    expect(fetch).toHaveBeenCalledTimes(3);
  });
  it("keeps credentials away from mock data and local PDF fetches", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    const fetch = vi.fn().mockResolvedValue(new Response("%PDF-synthetic"));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const { researchApi } = await import("./research");
    expect((await api.projects())[0].id).toBe("demo-project");
    await researchApi.experiments();
    expect(fetch).not.toHaveBeenCalled();
    const blob = await api.original({ id: "demo-contract", file_url: "/demo/synthetic-contract.pdf" });
    expect(await blob.text()).toBe("%PDF-synthetic");
    expect(fetch.mock.calls[0][0]).toBe("/demo/synthetic-contract.pdf");
    expect(fetch.mock.calls[0][1]).not.toHaveProperty("headers");
  });
});
