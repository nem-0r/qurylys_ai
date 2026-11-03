import type { ChatAnswer, ChatRequest } from "../chat-types";

export function syntheticChat(
  input: ChatRequest,
  documentId?: string,
): ChatAnswer {
  return {
    conversation_id: input.conversation_id ?? crypto.randomUUID(),
    answer: `Синтетический пример: 2 × 10 = 20.00. Модель и инструменты не вызывались.${documentId ? " Источник демонстрационного поля [S1]." : ""} Пример нормативной ссылки [S2] не является действующей нормой.`,
    citations: [
      ...(documentId
        ? [
            {
              ref: "S1",
              kind: "document" as const,
              document_id: documentId,
              page_no: 1,
              bbox: [48, 141, 330, 164],
              clause_id: null,
              title: "Синтетический документ",
            },
          ]
        : []),
      {
        ref: "S2",
        kind: "norm",
        document_id: null,
        page_no: null,
        bbox: null,
        clause_id: "DEMO-1",
        title: "Синтетическая норма — не для применения",
      },
    ],
    tool_trace: [
      {
        tool: "calculate_boq_line",
        args: { quantity: "2", unit_price: "10", line_total: "20.00" },
        status: "ok",
        duration_ms: 0,
        result_summary:
          "Синтетический пример результата: computed_total=20.00; инструмент не вызывался",
      },
    ],
    model: "synthetic/no-model",
    usage: { model_calls: 0, input_tokens: 0, output_tokens: 0, cost_usd: "0" },
    warnings: ["synthetic_data"],
  };
}
