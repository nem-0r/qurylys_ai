"use client";
import { useMutation } from "@tanstack/react-query";
import { api, apiFetch, USE_MOCKS } from "./client";
import type { ChatConversationsPage, ChatHistoryPage, ChatRequest } from "./chat-types";

export function useChatMutation(projectId: string) {
  return useMutation({
    mutationKey: ["chat", projectId],
    mutationFn: ({ input, signal }: { input: ChatRequest; signal: AbortSignal }) => api.chat(projectId, input, signal),
    // A retry can make another paid model call; only retry on explicit user action.
    retry: false,
  });
}


/** Read-only history requests never invoke a model. Mock mode has no persisted history. */
export const chatHistory = {
  conversations: async (projectId: string, cursor?: string | null, signal?: AbortSignal): Promise<ChatConversationsPage> => {
    if (USE_MOCKS) return { items: [], next_cursor: null };
    const params = new URLSearchParams({ limit: "20" });
    if (cursor) params.set("cursor", cursor);
    const response = await apiFetch(`/projects/${encodeURIComponent(projectId)}/chat/conversations?${params}`, { signal });
    return response.json();
  },
  messages: async (projectId: string, conversationId: string, cursor?: string | null, signal?: AbortSignal): Promise<ChatHistoryPage> => {
    if (USE_MOCKS) return { conversation_id: conversationId, items: [], next_cursor: null };
    const params = new URLSearchParams({ limit: "40" });
    if (cursor) params.set("cursor", cursor);
    const response = await apiFetch(`/projects/${encodeURIComponent(projectId)}/chat/conversations/${encodeURIComponent(conversationId)}/messages?${params}`, { signal });
    return response.json();
  },
};
