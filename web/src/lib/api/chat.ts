"use client";
import { useMutation } from "@tanstack/react-query";
import { api } from "./client";
import type { ChatRequest } from "./chat-types";

export function useChatMutation(projectId: string) {
  return useMutation({
    mutationKey: ["chat", projectId],
    mutationFn: (input: ChatRequest) => api.chat(projectId, input),
    // A retry can make another paid model call; only retry on explicit user action.
    retry: false,
  });
}
