/** Local scripted OpenAI protocol fixture, not an LLM or an API/tool stub. */
import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

export const MODEL = "qurylys-e2e-scripted";
export function completion(body) {
  if (body.model !== MODEL || body.stream === true || !Array.isArray(body.messages)) {
    throw new Error("Only non-streaming qurylys-e2e-scripted chat is supported");
  }
  const hasTool = body.messages.some((message) => message.role === "tool" && message.tool_call_id === "e2e-findings");
  if (!body.tools?.some((tool) => tool.function?.name === "list_findings")) throw new Error("Real list_findings tool schema required");
  const message = hasTool
    ? { role: "assistant", content: "Синтетический тест: инструмент проверил замечания проекта. Результат доступен в журнале инструментов." }
    : { role: "assistant", content: "", tool_calls: [{ id: "e2e-findings", type: "function", function: { name: "list_findings", arguments: "{}" } }] };
  return {
    id: "chatcmpl-qurylys-e2e", object: "chat.completion", created: 0, model: MODEL,
    choices: [{ index: 0, message, finish_reason: hasTool ? "stop" : "tool_calls" }],
    // Protocol fixture metadata only; these are not measured model tokens.
    usage: { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 },
  };
}
export function createChatMock({ delayMs = 0 } = {}) {
  return createServer(async (request, response) => {
    if (request.method === "GET" && request.url === "/health") {
      response.writeHead(200, { "content-type": "application/json" }).end('{"fixture":"qurylys-e2e-scripted"}'); return;
    }
    if (request.method !== "POST" || request.url !== "/v1/chat/completions") {
      response.writeHead(404).end(); return;
    }
    try {
      const chunks = []; let length = 0;
      for await (const chunk of request) {
        length += chunk.length;
        if (length > 128 * 1024) throw new Error("Fixture request too large");
        chunks.push(chunk);
      }
      const result = completion(JSON.parse(Buffer.concat(chunks).toString("utf8")));
      if (delayMs > 0) await new Promise((resolve) => setTimeout(resolve, delayMs));
      response.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(result));
    } catch {
      response.writeHead(400, { "content-type": "application/json" }).end('{"error":{"message":"Unsupported scripted fixture request","type":"invalid_request_error"}}');
    }
  });
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const delayMs = Number(process.env.QURYLYS_E2E_MODEL_DELAY_MS || "0");
  if (!Number.isInteger(delayMs) || delayMs < 0 || delayMs > 5000) throw new Error("Fixture delay must be 0–5000 ms");
  const server = createChatMock({ delayMs });
  server.listen(8019, "127.0.0.1", () => console.log("Scripted chat fixture: http://127.0.0.1:8019/v1 (no model; no prompt logging)"));
}
