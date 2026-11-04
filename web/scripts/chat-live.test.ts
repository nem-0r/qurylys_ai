import { API_URL } from "./live-transport";
/** Explicit live smoke: npm run smoke:chat, with the preview running on port 3101. */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { api, ApiError, USE_MOCKS } from "../src/lib/api/client";
import { ChatFailure } from "../src/components/chat-answer";
import { chatErrorKind } from "../src/lib/chat";

it("renders the setup card from a REAL chat response, and serves the preview/setup docs", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const projects = await api.projects();
  expect(projects.length).toBeGreaterThan(0);
  const preflight = await fetch(
    `${API_URL}/api/v1/projects/${projects[0].id}/chat`,
    {
      method: "OPTIONS",
      headers: {
        Origin: "http://localhost:3101",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
      },
    },
  );
  expect(preflight.status).toBe(200);
  expect(preflight.headers.get("access-control-allow-origin")).toBe(
    "http://localhost:3101",
  );
  let failure: ApiError | undefined;
  try {
    await api.chat(projects[0].id, {
      message: "Какие документы есть в проекте?",
      conversation_id: crypto.randomUUID(),
    });
  } catch (error) {
    expect(error).toBeInstanceOf(ApiError);
    failure = error as ApiError;
  }
  expect(failure?.status).toBe(503);
  expect(chatErrorKind(failure)).toBe("setup");
  const html = renderToStaticMarkup(
    createElement(ChatFailure, { error: failure, retry: () => undefined }),
  );
  expect(html).toContain('data-error-kind="setup"');
  expect(html).toContain("Модель ассистента не настроена");
  expect(html).toContain("QURYLYS_CHAT_PROVIDER");
  expect(html).toContain("QURYLYS_CHAT_MODEL_ID");
  expect(html).toContain('href="/docs/DEV_SETUP.md"');
  expect(html).toContain(failure!.problem.request_id!);
  const preview = await fetch("http://localhost:3101/assistant");
  expect(preview.status).toBe(200);
  const docs = await fetch("http://localhost:3101/docs/DEV_SETUP.md");
  expect(docs.status).toBe(200);
  expect(await docs.text()).toContain("QURYLYS_CHAT_PROVIDER");
  console.info(
    `REAL API ${failure!.status} ${failure!.problem.type}; request_id=${failure!.problem.request_id}; setup card rendered; preview :3101 and setup docs HTTP 200`,
  );
});
