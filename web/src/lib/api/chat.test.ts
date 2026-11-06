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
  it("POSTs the exact request with an encoded project ID and conversation ID to the same-origin BFF", async () => {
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
      "/api/v1/projects/project%2Fa%20b/chat",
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

it("passes abort to the real transport and does not retry a cancelled request", async () => {
  const controller = new AbortController();
  const fetch = vi.fn((_url: string, init: RequestInit) => new Promise<Response>((_resolve, reject) => {
    init.signal!.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")), { once: true });
  }));
  vi.stubGlobal("fetch", fetch);
  const { api } = await import("./client");
  const pending = api.chat("p", { message: "q" }, controller.signal);
  controller.abort();
  await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0][1].signal).toBe(controller.signal);
  await expect(api.chat("p", { message: "q" }, controller.signal)).rejects.toMatchObject({ name: "AbortError" });
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("reads paginated project-fenced history via GET only, preserving public snapshot strings", async () => {
  const fetch = vi.fn().mockResolvedValueOnce(Response.json({ items: [{ id: "opaque.v1", created_at: "2026-11-06" }], next_cursor: "next" })).mockResolvedValueOnce(Response.json({ conversation_id: "opaque.v1", items: [{ kind: "assistant", payload: { answer: { answer: "Сумма 9007199254740993.02" } } }], next_cursor: null }));
  vi.stubGlobal("fetch", fetch);
  const { chatHistory } = await import("./chat");
  expect((await chatHistory.conversations("project/a", "cursor/a")).next_cursor).toBe("next");
  const page = await chatHistory.messages("project/a", "opaque.v1", "before/a");
  expect(page.items[0].payload.answer?.answer).toContain("9007199254740993.02");
  expect(fetch.mock.calls.map((call) => call[0])).toEqual(["/api/v1/projects/project%2Fa/chat/conversations?limit=20&cursor=cursor%2Fa", "/api/v1/projects/project%2Fa/chat/conversations/opaque.v1/messages?limit=40&cursor=before%2Fa"]);
  expect(fetch.mock.calls.every((call) => !call[1].method || call[1].method === "GET")).toBe(true);
});
