/** Public wire schema from agents/schemas.py. No model reasoning is part of this contract. */
export interface ChatRequest {
  message: string;
  conversation_id?: string | null;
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
}
