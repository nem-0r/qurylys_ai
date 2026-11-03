import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
beforeEach(() => vi.resetModules());
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });
describe("BoQ transport", () => {
  it("uses the real endpoint with encoded document IDs and authentication, retaining run metadata", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001");
    vi.stubEnv("NEXT_PUBLIC_API_TOKEN", "test-token");
    const response = { extraction_run_id: "run", lines: [{ quantity: "9007199254740993.0100" }] };
    const fetch = vi.fn().mockResolvedValue(Response.json(response));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    expect(await api.boqLines("doc/a")).toEqual(response);
    expect(fetch.mock.calls[0][0]).toBe("http://localhost:8001/api/v1/documents/doc%2Fa/boq-lines");
    expect(fetch.mock.calls[0][1].headers.get("Authorization")).toBe("Bearer test-token");
  });
  it("keeps failures visible rather than replacing them with empty rows", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ title: "Unavailable" }, { status: 503 })));
    const { api } = await import("./client");
    await expect(api.boqLines("doc")).rejects.toMatchObject({ status: 503 });
  });
  it("does not invent a table for a contract or uploaded mock BoQ", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    expect((await api.boqLines("demo-contract")).lines).toEqual([]);
    const uploaded = await api.upload("demo-project", new File(["%PDF-test"], "boq.pdf"), "boq");
    expect(await api.boqLines(uploaded.document_id)).toEqual({ extraction_run_id: null, lines: [] });
    expect(fetch).not.toHaveBeenCalled();
    URL.revokeObjectURL((await api.document(uploaded.document_id)).file_url!);
  });
  it("replays the actual synthetic KZ extraction as independent immutable snapshots", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    const { api } = await import("./client");
    const first = await api.boqLines("demo-boq");
    expect(first.lines).toHaveLength(8);
    expect(first.lines.find((l) => l.item_code === "2")?.parse_flags).toContain("continuation_merged");
    expect(first.lines[1].description).toBe("Топырақты экскаватормен қазу");
    first.lines[1].description = "changed";
    expect((await api.boqLines("demo-boq")).lines[1].description).toBe("Топырақты экскаватормен қазу");
    expect((await api.pages("demo-boq"))[0].width).toBe(595);
    expect((await api.document("demo-boq")).file_url).toBe("/demo-boq.pdf");
  });
});
