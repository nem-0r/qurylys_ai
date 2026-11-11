// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import { LocalePreview } from "./i18n-provider";
import { chatHistory } from "@/lib/api/chat";
import { syntheticChat } from "@/lib/api/mocks/chat";
import type { ChatAnswer } from "@/lib/api/chat-types";
import { Conversation } from "./assistant-page";

let host: HTMLDivElement, root: Root, client: QueryClient;
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(chatHistory, "conversations").mockResolvedValue({ items: [], next_cursor: null });
  vi.spyOn(chatHistory, "messages").mockImplementation(async (_p, id) => ({ conversation_id: id, items: [], next_cursor: null }));
  Element.prototype.scrollIntoView = vi.fn();
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
  client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
});
afterEach(async () => {
  await act(async () => root.unmount());
  client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers();
});
async function show(projectId: string, locale: "ru" | "kk" = "ru") {
  await act(async () => root.render(createElement(QueryClientProvider, { client }, createElement(LocalePreview, { locale }, createElement(Conversation, { key: projectId, projectId })))));
  if (vi.isFakeTimers()) await tick(1);
}
async function send(message: string) {
  const input = host.querySelector("textarea")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(input, message);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
}
async function tick(ms: number) { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); }
it("keeps pending seconds then records completed elapsed time without resetting on later renders", async () => {
  vi.useFakeTimers();
  let finish!: (answer: ChatAnswer) => void;
  vi.spyOn(api, "chat").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
  await show("p"); await send("Question");
  expect(api.chat).toHaveBeenCalledExactlyOnceWith("p", expect.objectContaining({ message: "Question" }), expect.any(AbortSignal));
  await tick(3000);
  expect(host.querySelector('[role="status"]')?.textContent).toContain("3 с");
  await act(async () => finish({ ...syntheticChat({ message: "Question" }, "d"), verified: true }));
  await tick(10);
  expect(host.textContent).toContain("Время ответа3 с");
  expect(host.querySelector('[role="status"]')).toBeNull();
  await tick(5000);
  expect(host.textContent).toContain("Время ответа3 с");
});
it("drops the old conversation and ignores its late response when the selected project changes", async () => {
  vi.useFakeTimers();
  let finish!: (answer: ChatAnswer) => void;
  vi.spyOn(api, "chat").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
  await show("project-a"); await send("Private project A question");
  await show("project-b");
  await act(async () => finish({ ...syntheticChat({ message: "Question" }, "d"), answer: "Private A answer", verified: true }));
  await tick(10);
  expect(vi.mocked(api.chat).mock.calls[0][2]?.aborted).toBe(true);
  expect(host.textContent).not.toContain("Private project A question");
  expect(host.textContent).not.toContain("Private A answer");
  expect(host.textContent).not.toContain("Время ответа");
});

it("aborts browser waiting, permits a new turn and ignores a late cancelled result", async () => {
  vi.useFakeTimers();
  const finishes: ((answer: ChatAnswer) => void)[] = [];
  vi.spyOn(api, "chat").mockImplementation(() => new Promise((resolve) => { finishes.push(resolve); }));
  await show("p"); await send("First");
  const signal = vi.mocked(api.chat).mock.calls[0][2]!;
  const cancel = [...host.querySelectorAll("button")].find((button) => button.textContent === "Отменить ожидание")!;
  await act(async () => cancel.click());
  expect(signal.aborted).toBe(true);
  expect(host.textContent).toContain("Обработка на сервере и расходы могут продолжаться");
  await send("Second");
  expect(api.chat).toHaveBeenCalledTimes(2);
  await act(async () => finishes[1]({ ...syntheticChat({ message: "Second" }, "d"), answer: "Second answer" }));
  await tick(10);
  await act(async () => finishes[0]({ ...syntheticChat({ message: "First" }, "d"), answer: "Cancelled answer" }));
  await tick(10);
  expect(host.textContent).toContain("Second answer");
  expect(host.textContent).not.toContain("Cancelled answer");
});

const savedAnswer = { ...syntheticChat({ message: "Saved question" }, "d"), conversation_id: "saved", answer: "Saved public answer", verified: true };
const events = (request: string, question: string, answer: string) => [
  { id: `${request}-user`, request_id: request, kind: "user" as const, text: question, payload: {}, created_at: "2026-11-06T00:00:00Z" },
  { id: `${request}-assistant`, request_id: request, kind: "assistant" as const, text: null, payload: { answer: { ...savedAnswer, answer }, elapsed_ms: 1250 }, created_at: "2026-11-06T00:00:01Z" },
];

it("restores persisted public messages, citations and trace after reload without any model POST", async () => {
  vi.useFakeTimers();
  vi.mocked(chatHistory.conversations).mockResolvedValue({ items: [{ id: "saved", created_at: "2026-11-06T00:00:00Z" }], next_cursor: null });
  vi.mocked(chatHistory.messages).mockResolvedValue({ conversation_id: "saved", items: events("request", "Saved question", "Saved public answer"), next_cursor: null });
  const post = vi.spyOn(api, "chat");
  await show("p"); await tick(10);
  expect(host.textContent).toContain("Saved question"); expect(host.textContent).toContain("Saved public answer");
  expect(host.textContent).toContain("calculate_boq_line");
  expect(host.querySelector('a[href*="analyzer?document="]')).not.toBeNull();
  expect(post).not.toHaveBeenCalled();
  await act(async () => root.unmount()); client.clear(); root = createRoot(host);
  await show("p"); await tick(10);
  expect(host.textContent).toContain("Saved public answer");
  expect(chatHistory.messages).toHaveBeenCalledTimes(2);
  expect(post).not.toHaveBeenCalled();
});

it("restores the selected older conversation per project and loads older pages without inference", async () => {
  vi.useFakeTimers();
  localStorage.setItem("qurylys-chat-conversation:p", "saved");
  vi.mocked(chatHistory.conversations).mockResolvedValue({ items: [{ id: "newest", created_at: "2026-11-07" }, { id: "saved", created_at: "2026-11-06" }], next_cursor: null });
  vi.mocked(chatHistory.messages).mockImplementation(async (_project, id, cursor) => ({ conversation_id: id, items: cursor ? events("old", "Older question", "Older answer") : events("new", "Recent question", "Recent answer"), next_cursor: cursor ? null : "before-new" }));
  const post = vi.spyOn(api, "chat");
  await show("p"); await tick(10);
  expect(host.querySelector("select")?.value).toBe("saved");
  expect(host.textContent).toContain("Recent answer"); expect(host.textContent).not.toContain("Older answer");
  const earlier = [...host.querySelectorAll("button")].find((button) => button.textContent === "Предыдущие сообщения")!;
  await act(async () => earlier.click()); await tick(10);
  expect(host.textContent!.indexOf("Older answer")).toBeLessThan(host.textContent!.indexOf("Recent answer"));
  expect(chatHistory.messages).toHaveBeenLastCalledWith("p", "saved", "before-new", expect.any(AbortSignal));
  expect(post).not.toHaveBeenCalled();
});

it("shows unresolved stored requests honestly and explicit retry uses a fresh request id", async () => {
  vi.useFakeTimers();
  vi.mocked(chatHistory.conversations).mockResolvedValue({ items: [{ id: "saved", created_at: "2026-11-06" }], next_cursor: null });
  vi.mocked(chatHistory.messages).mockResolvedValue({ conversation_id: "saved", items: [events("old-request", "Unresolved question", "unused")[0]], next_cursor: null });
  const post = vi.spyOn(api, "chat").mockImplementation(() => new Promise(() => {}));
  await show("p"); await tick(10);
  expect(host.textContent).toContain("может повторно расходовать бюджет");
  const retry = [...host.querySelectorAll("button")].find((button) => button.textContent === "Повторить запрос")!;
  await act(async () => retry.click());
  expect(post).toHaveBeenCalledExactlyOnceWith("p", expect.objectContaining({ message: "Unresolved question", conversation_id: "saved", request_id: expect.any(String) }), expect.any(AbortSignal));
  expect(post.mock.calls[0][1].request_id).not.toBe("old-request");
});

it("changing conversations aborts the old browser wait and fences its late answer", async () => {
  vi.useFakeTimers();
  vi.mocked(chatHistory.conversations).mockResolvedValue({ items: [{ id: "saved", created_at: "2026-11-06" }], next_cursor: null });
  vi.mocked(chatHistory.messages).mockResolvedValue({ conversation_id: "saved", items: [], next_cursor: null });
  let finish!: (answer: ChatAnswer) => void;
  const post = vi.spyOn(api, "chat").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
  await show("p"); await tick(10); await send("Old conversation");
  const fresh = [...host.querySelectorAll("button")].find((button) => button.textContent === "Новый диалог")!;
  await act(async () => fresh.click());
  expect(post.mock.calls[0][2]?.aborted).toBe(true);
  await act(async () => finish({ ...savedAnswer, answer: "Late other conversation answer" })); await tick(10);
  expect(host.textContent).not.toContain("Late other conversation answer");
  expect(host.textContent).not.toContain("Old conversation");
});

it.each((["ru", "kk"] as const).flatMap((locale) => (["conversations", "messages"] as const).map((endpoint) => ({ locale, endpoint }))))("keeps draft/focus/request after $locale $endpoint refresh failure", async ({ locale, endpoint }) => {
  vi.useFakeTimers();
  vi.mocked(chatHistory.conversations).mockResolvedValue({ items: [{ id: "saved", created_at: "2026-11-06" }], next_cursor: null });
  vi.mocked(chatHistory.messages).mockResolvedValue({ conversation_id: "saved", items: events("saved-request", "Saved question", "Saved public answer"), next_cursor: null });
  const post = vi.spyOn(api, "chat").mockImplementation(() => new Promise(() => {}));
  await show("p", locale); await tick(10); await send("Pending question");
  const input = host.querySelector("textarea")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(input, "Unsent draft");
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
  });
  vi.mocked(chatHistory[endpoint]).mockRejectedValue(new Error("Temporary network failure"));
  await act(async () => { await client.refetchQueries({ queryKey: [endpoint === "messages" ? "chat-history" : "chat-conversations", "p"] }); });
  await tick(10);
  expect(host.querySelector("textarea")).toBe(input);
  expect(input.value).toBe("Unsent draft");
  expect(document.activeElement).toBe(input);
  expect(host.textContent).toContain("Saved public answer");
  expect(host.textContent).toContain("Pending question");
  expect(host.textContent).toContain(locale === "ru" ? "История не обновлена" : "Тарих жаңартылмады");
  expect(post.mock.calls[0][2]?.aborted).toBe(false);
  expect(post).toHaveBeenCalledTimes(1);
  vi.mocked(chatHistory.conversations).mockResolvedValue({ items: [{ id: "saved", created_at: "2026-11-06" }], next_cursor: null });
  vi.mocked(chatHistory.messages).mockResolvedValue({ conversation_id: "saved", items: events("saved-request", "Saved question", "Saved public answer"), next_cursor: null });
  await act(async () => { await client.refetchQueries({ queryKey: [endpoint === "messages" ? "chat-history" : "chat-conversations", "p"] }); });
  await tick(10);
  expect(host.querySelector("textarea")).toBe(input);
  expect(input.value).toBe("Unsent draft");
  expect(document.activeElement).toBe(input);
  expect(host.textContent).not.toContain(locale === "ru" ? "История не обновлена" : "Тарих жаңартылмады");
  expect(post.mock.calls[0][2]?.aborted).toBe(false);
});


it.each((["conversations", "messages"] as const).flatMap((endpoint) => [401, 403, 404].map((status) => ({ endpoint, status }))))("hides cached chat on $endpoint $status through a 503 retry until successful read", async ({ endpoint, status }) => {
  vi.useFakeTimers();
  const conversations = { items: [{ id: "saved", created_at: "2026-11-06" }], next_cursor: null };
  const messages = { conversation_id: "saved", items: events("request", "Saved question", "Saved public answer"), next_cursor: null };
  vi.mocked(chatHistory.conversations).mockResolvedValue(conversations);
  vi.mocked(chatHistory.messages).mockResolvedValue(messages);
  const post = vi.spyOn(api, "chat");
  await show("p"); await tick(10);
  const key = [endpoint === "messages" ? "chat-history" : "chat-conversations", "p"];
  vi.mocked(chatHistory[endpoint]).mockRejectedValue(new ApiError(status, { type: "about:blank", title: "Refused", status }));
  await act(async () => { await client.refetchQueries({ queryKey: key }); }); await tick(10);
  expect(host.textContent).not.toContain("Saved public answer");
  expect(host.querySelector("textarea")).toBeNull();
  vi.mocked(chatHistory[endpoint]).mockRejectedValue(new ApiError(503, { type: "about:blank", title: "Unavailable", status: 503 }));
  await act(async () => { await client.refetchQueries({ queryKey: key }); }); await tick(10);
  expect(host.textContent).not.toContain("Saved public answer");
  expect(host.querySelector("textarea")).toBeNull();
  vi.mocked(chatHistory.conversations).mockResolvedValue(conversations);
  vi.mocked(chatHistory.messages).mockResolvedValue(messages);
  await act(async () => { await client.refetchQueries({ queryKey: key }); }); await tick(10);
  expect(host.textContent).toContain("Saved public answer");
  expect(host.querySelector("textarea")).not.toBeNull();
  expect(post).not.toHaveBeenCalled();
});
