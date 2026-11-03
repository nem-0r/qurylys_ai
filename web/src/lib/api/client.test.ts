import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

beforeEach(() => {
  vi.resetModules();
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("mock workflow", () => {
  async function client() {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    return (await import("./client")).api;
  }
  it("appends review history without replacing the extraction", async () => {
    const api = await client();
    await api.review("demo-contract", "f-number", {
      action: "correct",
      value: "DEMO-002",
      reason: "Synthetic correction",
    });
    await api.review("demo-contract", "f-number", { action: "approve" });
    const field = (await api.fields("demo-contract"))[0];
    expect(field.value).toBe("DEMO-001");
    expect(field.reviews.map((r) => r.action)).toEqual(["correct", "approve"]);
    expect(field.reviews[0].value).toBe("DEMO-002");
  });
  it("rejects corrections without a reason", async () => {
    const api = await client();
    await expect(
      api.review("demo-contract", "f-number", {
        action: "correct",
        value: "other",
        reason: " ",
      }),
    ).rejects.toThrow();
    expect((await api.fields("demo-contract"))[0].reviews).toEqual([]);
  });
  it("keeps new projects isolated and research results empty", async () => {
    const api = await client();
    const project = await api.createProject({
      name: "Test project",
      description: "",
      language: "kk",
    });
    expect(await api.documents(project.id)).toEqual([]);
    expect(await api.findings(project.id)).toEqual([]);
    expect((await api.experiments())[0].results).toEqual([]);
  });
  it("accepts an original without inventing processing or extracted fields", async () => {
    const api = await client();
    const result = await api.upload(
      "demo-project",
      new File(["%PDF-test"], "synthetic.pdf", { type: "application/pdf" }),
      "contract",
    );
    expect((await api.jobs(result.document_id))[0].status).toBe("PENDING");
    expect(await api.fields(result.document_id)).toEqual([]);
    const document = await api.document(result.document_id);
    expect(document.file_url).toMatch(/^blob:/);
    URL.revokeObjectURL(document.file_url!);
  });
});

describe("live transport", () => {
  it("uses configured URL, encoded IDs, and append-only review endpoint", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "https://api.example.test/");
    const fetch = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ id: "review" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const input = {
      action: "correct" as const,
      value: "42",
      reason: "Checked original",
    };
    await api.review("doc/a", "field b", input);
    expect(fetch).toHaveBeenCalledWith(
      "https://api.example.test/api/v1/documents/doc%2Fa/fields/field%20b/reviews",
      expect.objectContaining({ method: "POST", body: JSON.stringify(input) }),
    );
  });
  it("surfaces HTTP errors instead of substituting demo data", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("", { status: 503 })),
    );
    const { api, ApiError } = await import("./client");
    await expect(api.projects()).rejects.toBeInstanceOf(ApiError);
  });
});
