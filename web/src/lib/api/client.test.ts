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
      expected_seq: 0,
      reason_code: "wrong_value",
    });
    await api.review("demo-contract", "f-number", {
      action: "approve",
      expected_seq: 1,
    });
    const field = (await api.fields("demo-contract"))[0];
    expect(field.current_value).toBe("DEMO-002");
    expect(field.normalized_value).toBe("DEMO-001");
    expect(field.reviews.map((r) => r.action)).toEqual(["correct", "approve"]);
    expect(field.reviews[0].corrected_value).toBe("DEMO-002");
  });
  it("rejects corrections without a reason", async () => {
    const api = await client();
    await expect(
      api.review("demo-contract", "f-number", {
        action: "correct",
        value: "other",
        expected_seq: 0,
      }),
    ).rejects.toThrow();
    expect((await api.fields("demo-contract"))[0].reviews).toEqual([]);
  });
  it("keeps new projects isolated and research results empty", async () => {
    const api = await client();
    const project = await api.createProject({
      name: "Test project",
      description: "",
      allow_hosted_llm: false,
    });
    expect(await api.documents(project.id)).toEqual([]);
    expect((await api.findings(project.id)).items).toEqual([]);
    expect((await api.findings(project.id)).run).toBeNull();
    expect((await api.experiments())[0].status).toBe("draft");
    expect((await api.experiments())[0]).not.toHaveProperty("results");
  });
  it("accepts an original without inventing processing or extracted fields", async () => {
    const api = await client();
    const result = await api.upload(
      "demo-project",
      new File(["%PDF-test"], "synthetic.pdf", { type: "application/pdf" }),
      "contract",
    );
    expect((await api.jobs(result.document_id))[0].status).toBe("QUEUED");
    expect(await api.fields(result.document_id)).toEqual([]);
    const document = await api.document(result.document_id);
    const listed = (await api.documents("demo-project")).find((item) => item.id === result.document_id)!;
    expect(listed.index_status).toBe("not_indexed");
    expect(listed.latest_job?.id).toBe(result.job_id);
    expect(listed.latest_job?.status).toBe("QUEUED");
    await api.cancelJob(result.job_id);
    expect((await api.documents("demo-project")).find((item) => item.id === result.document_id)?.latest_job?.status).toBe("CANCELLED");
    expect(document.file_url).toMatch(/^blob:/);
    URL.revokeObjectURL(document.file_url!);
  });
});

describe("live transport", () => {
  it("uses same-origin URL, encoded IDs, and append-only review endpoint", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "https://api.example.test/");
    const fetch = vi.fn().mockResolvedValue(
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
      expected_seq: 0,
      reason_code: "wrong_value" as const,
    };
    await api.review("doc/a", "field b", input);
    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/documents/doc%2Fa/fields/field%20b/reviews",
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

describe("real API contracts", () => {
  it("parses RFC 9457 duplicate metadata and title/detail", async () => {
    const { parseProblem } = await import("./client");
    const error = await parseProblem(
      new Response(
        JSON.stringify({
          title: "Duplicate document",
          detail: "Already uploaded",
          existing_id: "doc-1",
        }),
        {
          status: 409,
          headers: { "Content-Type": "application/problem+json" },
        },
      ),
    );
    expect(error.message).toBe("Duplicate document: Already uploaded");
    expect(error.problem.existing_id).toBe("doc-1");
    expect(error.status).toBe(409);
  });
  it.each(["", "null", "<html>unavailable</html>"])(
    "handles non-problem bodies: %s",
    async (body) => {
      const { parseProblem } = await import("./client");
      expect(
        (await parseProblem(new Response(body, { status: 503 }))).message,
      ).toBe("API 503");
    },
  );
  it("follows opaque cursors and unwraps fields", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(
        Response.json({ items: [{ id: "p1" }], next_cursor: "a+/=" }),
      )
      .mockResolvedValueOnce(
        Response.json({ items: [{ id: "p2" }], next_cursor: null }),
      )
      .mockResolvedValueOnce(
        Response.json({ extraction_run_id: null, fields: [] }),
      );
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    expect(await api.projects()).toEqual([{ id: "p1" }, { id: "p2" }]);
    expect(fetch.mock.calls[1][0]).toContain("cursor=a%2B%2F%3D");
    expect(await api.fields("d")).toEqual([]);
  });
  it("sends doc_type and a UUID idempotency key on each upload action", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
    const fetch = vi
      .fn()
      .mockImplementation(() =>
        Promise.resolve(
          Response.json({ document_id: "d", job_id: "j" }, { status: 202 }),
        ),
      );
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const file = new File(["%PDF-test"], "test.pdf");
    await api.upload("p", file, "contract");
    await api.upload("p", file, "contract");
    const first = fetch.mock.calls[0][1];
    expect(first.body.get("doc_type")).toBe("contract");
    expect(first.body.get("file")).toBeInstanceOf(File);
    expect(first.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(first.headers.get("Idempotency-Key")).not.toBe(
      fetch.mock.calls[1][1].headers.get("Idempotency-Key"),
    );
  });
});
