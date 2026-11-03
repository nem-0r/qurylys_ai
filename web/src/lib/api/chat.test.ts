import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
describe("chat wire contract", () => {
  it("POSTs the exact request with an encoded project ID and conversation ID to port 8001", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001/");
    const answer = {
      conversation_id: "turn-1",
      answer: "Fact [S1]",
      citations: [],
      tool_trace: [],
      model: "local",
      usage: {
        model_calls: 1,
        input_tokens: 10,
        output_tokens: 5,
        cost_usd: "0",
      },
      warnings: [],
    };
    const fetch = vi.fn().mockResolvedValue(Response.json(answer));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const input = { message: "Проверьте смету", conversation_id: "turn-1" };
    expect(await api.chat("project/a b", input)).toEqual(answer);
    expect(fetch).toHaveBeenCalledExactlyOnceWith(
      "http://localhost:8001/api/v1/projects/project%2Fa%20b/chat",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify(input),
        headers: expect.any(Headers),
      }),
    );
    expect(fetch.mock.calls[0][1].headers.get("Content-Type")).toBe("application/json");
  });
  it.each([
    [503, "model-not-configured"],
    [429, "budget-exceeded"],
    [503, "model-unavailable"],
  ])(
    "preserves the %s %s problem and partial trace without a mock fallback",
    async (status, slug) => {
      const problem = {
        type: `https://qurylys.local/errors/${slug}`,
        title: "Chat failed",
        detail: "Provider detail",
        model: "model-x",
        tool_trace: [
          {
            tool: "calculate_boq_line",
            args: { quantity: "2" },
            status: "ok",
            duration_ms: 8,
            result_summary: "computed_total=20.00",
          },
        ],
      };
      const fetch = vi
        .fn()
        .mockResolvedValue(Response.json(problem, { status }));
      vi.stubGlobal("fetch", fetch);
      const { api, ApiError } = await import("./client");
      try {
        await api.chat("p", { message: "q" });
        expect.fail("must fail");
      } catch (error) {
        expect(error).toBeInstanceOf(ApiError);
        expect((error as InstanceType<typeof ApiError>).problem).toMatchObject(
          problem,
        );
        expect((error as InstanceType<typeof ApiError>).status).toBe(status);
      }
      expect(fetch).toHaveBeenCalledTimes(1);
    },
  );
  it("uses the same schema for explicitly synthetic mocks and isolates new projects", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    const answer = await api.chat("demo-project", {
      message: "q",
      conversation_id: "demo-turn",
    });
    expect(answer).toMatchObject({
      conversation_id: "demo-turn",
      model: "synthetic/no-model",
      usage: { model_calls: 0 },
      warnings: ["synthetic_data"],
    });
    expect(
      answer.citations.find((c) => c.kind === "document")?.document_id,
    ).toBe("demo-contract");
    expect(answer.tool_trace[0]).toMatchObject({
      tool: "calculate_boq_line",
      status: "ok",
      duration_ms: 0,
    });
    const project = await api.createProject({
      name: "Empty synthetic project",
      description: "",
    });
    expect(
      (await api.chat(project.id, { message: "q" })).citations.some(
        (c) => c.kind === "document",
      ),
    ).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
  });
});
