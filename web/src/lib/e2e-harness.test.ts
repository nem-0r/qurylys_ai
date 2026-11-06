import { afterEach, expect, it } from "vitest";
import { localStack } from "../../e2e/local-stack.mjs";
import { completion, createChatMock, MODEL } from "../../scripts/e2e-chat-mock.mjs";
import type { Server } from "node:http";

let server: Server | undefined;
afterEach(async () => { if (server) await new Promise<void>((resolve) => server!.close(() => resolve())); server = undefined; });
it("refuses external stacks, credentials, the wrong backend port and unsafe frontend ports", () => {
  expect(localStack({})).toEqual({ port: "3120", baseURL: "http://127.0.0.1:3120", upstream: "http://localhost:8001" });
  for (const QURYLYS_API_URL of ["http://localhost:8000", "https://example.com:8001", "http://localhost:8001/api", "http://secret@localhost:8001", "http://127.0.0.1:8001/?token=x"]) {
    expect(() => localStack({ QURYLYS_API_URL })).toThrow();
  }
  for (const QURYLYS_E2E_PORT of ["80", "8000", "8001", "65536", "3120;echo secret"]) expect(() => localStack({ QURYLYS_E2E_PORT })).toThrow();
});
it("allows only an explicit loopback isolated test API on 8002", () => {
  expect(() => localStack({ QURYLYS_API_URL: "http://127.0.0.1:8002" })).toThrow();
  expect(localStack({ QURYLYS_E2E_ALLOW_ISOLATED_API: "true", QURYLYS_API_URL: "http://127.0.0.1:8002" }).upstream).toBe("http://127.0.0.1:8002");
  for (const QURYLYS_API_URL of ["http://example.com:8002", "http://localhost:8000", "http://localhost:8003", "http://localhost:8002/api", "http://secret@localhost:8002"]) expect(() => localStack({ QURYLYS_E2E_ALLOW_ISOLATED_API: "true", QURYLYS_API_URL })).toThrow();
});
it("serves a two-step OpenAI protocol fixture over local HTTP without stubbing backend tools", async () => {
  server = createChatMock();
  await new Promise<void>((resolve) => server!.listen(0, "127.0.0.1", resolve));
  const address = server.address(); if (!address || typeof address === "string") throw new Error("No test port");
  const url = `http://127.0.0.1:${address.port}`;
  const tools = [{ type: "function", function: { name: "list_findings", parameters: { type: "object", properties: {} } } }];
  const call = (body: unknown) => fetch(`${url}/v1/chat/completions`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const first = await call({ model: MODEL, tools, messages: [{ role: "user", content: "synthetic" }] });
  expect(first.status).toBe(200);
  const choice = (await first.json()).choices[0];
  expect(choice.finish_reason).toBe("tool_calls");
  expect(choice.message.tool_calls[0].function).toEqual({ name: "list_findings", arguments: "{}" });
  const final = await call({ model: MODEL, tools, messages: [choice.message, { role: "tool", tool_call_id: "e2e-findings", content: "synthetic result" }] });
  expect(final.status).toBe(200); expect((await final.json()).choices[0].finish_reason).toBe("stop");
  expect((await call({ model: "unrelated-model", tools, messages: [] })).status).toBe(400);
  expect((await fetch(`${url}/unrelated`)).status).toBe(404);
  expect(() => completion({ model: MODEL, tools: [], messages: [] })).toThrow();
  expect(() => completion({ model: MODEL, tools, stream: true, messages: [] })).toThrow();
});
