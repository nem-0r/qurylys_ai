/** Public wire schema from agents/schemas.py. No model reasoning is part of this contract. */
export interface ChatRequest {
  message: string;
  conversation_id?: string | null;
  request_id?: string;
}
export interface Citation {
  ref: string;
  kind: "document" | "norm";
  document_id?: string | null;
  page_no?: number | null;
  bbox?: number[] | null;
  clause_id?: string | null;
  title?: string | null;
}
export interface ToolTraceEntry {
  tool: string;
  args: Record<string, unknown>;
  status: "ok" | "empty" | "error" | "unavailable" | "rejected";
  duration_ms: number;
  result_summary: string;
}
export interface ChatUsage {
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: string;
}
export interface ChatAnswer {
  conversation_id: string;
  answer: string;
  citations: Citation[];
  tool_trace: ToolTraceEntry[];
  model: string;
  usage: ChatUsage;
  warnings: string[];
  /** Checks numeric grounding only, not factual correctness. Omitted by older APIs. */
  verified?: boolean;
}

export interface ChatConversation { id: string; created_at: string }
export interface ChatHistoryMessage {
  id: string; request_id: string; kind: "user" | "assistant" | "error";
  text: string | null; created_at: string;
  payload: { answer?: ChatAnswer; elapsed_ms?: number; problem?: { status: number; slug: string; title: string; tool_trace?: ToolTraceEntry[]; model?: string } };
}
export interface ChatConversationsPage { items: ChatConversation[]; next_cursor: string | null }
export interface ChatHistoryPage { conversation_id: string; items: ChatHistoryMessage[]; next_cursor: string | null }
