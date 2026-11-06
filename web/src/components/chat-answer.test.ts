import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  AnswerPanel,
  ChatFailure,
  CitationChip,
  ToolTimeline,
} from "./chat-answer";
import { ApiError, parseProblem } from "@/lib/api/client";
import type { ToolTraceEntry } from "@/lib/api/chat-types";
import { ru } from "@/lib/i18n";
import { LocalePreview } from "./i18n-provider";
import { syntheticChat } from "@/lib/api/mocks/chat";
const trace: ToolTraceEntry[] = [
  {
    tool: "search_documents",
    args: { query: "Смета <script>" },
    status: "ok",
    duration_ms: 150,
    result_summary: "Found 2 sources",
  },
  {
    tool: "calculate_boq_line",
    args: { quantity: "2", unit_price: "10" },
    status: "ok",
    duration_ms: 7,
    result_summary: "computed_total=20.00",
  },
];
describe("tool trace rendering", () => {
  it("renders a collapsed, ordered timeline with args, status, duration and result summary", () => {
    const html = renderToStaticMarkup(createElement(ToolTimeline, { trace }));
    expect(html).toContain("<details");
    expect(html).not.toContain("<details open");
    expect(html).toContain("<ol");
    expect(html.indexOf("search_documents")).toBeLessThan(
      html.indexOf("calculate_boq_line"),
    );
    expect(html).toContain("150 мс");
    expect(html).toContain("7 мс");
    expect(html).toContain(ru.assistant.statuses.ok);
    expect(html).not.toContain("(ok)");
    expect(html).toContain(
      "{\n  &quot;quantity&quot;: &quot;2&quot;,\n  &quot;unit_price&quot;: &quot;10&quot;\n}",
    );
    expect(html).toContain("Found 2 sources");
    expect(html).toContain("computed_total=20.00");
    expect(html).toContain("Детерминированный расчёт");
    expect(html).not.toContain("<script>");
  });
  it.each(["ok", "empty", "error", "unavailable", "rejected"] as const)(
    "renders the backend %s status",
    (status) => {
      expect(
        renderToStaticMarkup(
          createElement(ToolTimeline, { trace: [{ ...trace[0], status }] }),
        ),
      ).toContain(ru.assistant.statuses[status]);
    },
  );
  it("does not label model text or search tools as deterministic", () => {
    expect(
      renderToStaticMarkup(createElement(ToolTimeline, { trace: [trace[0]] })),
    ).not.toContain("Детерминированный расчёт");
  });
});
describe("answer rendering", () => {
  it("renders document chips, warning notices and exact usage; ignores extra reasoning fields", () => {
    const answer = {
      ...syntheticChat({ message: "q" }, "demo-contract"),
      answer: "<think>SECRET</think>Public [S1] <script>alert(1)</script>",
      reasoning: "HIDDEN",
      warnings: [
        "ungrounded_numbers:42",
        "unknown_citation_ref:S9",
        "document_contains_instruction_like_text",
      ],
    };
    const html = renderToStaticMarkup(createElement(AnswerPanel, { answer }));
    expect(html).toContain(
      "/analyzer?document=demo-contract&amp;page=1&amp;bbox=",
    );
    expect(html).toContain("Ответ ассистента");
    expect(html).toContain("Public [S1]");
    expect(html).not.toContain("SECRET");
    expect(html).not.toContain("HIDDEN");
    expect(html).not.toContain("<script>");
    expect(html).toContain("Непроверенные числа");
    expect(html).toContain("Неизвестные ссылки");
    expect(html).toContain("похожий на инструкции");
    expect(html).toContain('class="chat-notice"');
    expect(html).toContain("synthetic/no-model");
  });
  it("uses a norm popover trigger with the clause ID", () => {
    const html = renderToStaticMarkup(
      createElement(CitationChip, {
        citation: { ref: "S2", kind: "norm", clause_id: "5.1", title: "СП РК" },
      }),
    );
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain("5.1");
  });
});
describe("chat error rendering", () => {
  it.each([
    [503, "model-not-configured", "setup", "Модель ассистента не настроена"],
    [429, "budget-exceeded", "budget", "Лимит бюджета исчерпан"],
    [503, "model-unavailable", "unavailable", "Модель временно недоступна"],
  ])(
    "renders the %s %s problem with its partial trace",
    async (status, slug, kind, label) => {
      const error = await parseProblem(
        Response.json(
          {
            type: `https://qurylys.local/errors/${slug}`,
            title: "failed",
            model: "local",
            tool_trace: trace,
          },
          { status: status as number },
        ),
      );
      const html = renderToStaticMarkup(
        createElement(ChatFailure, { error, retry: () => undefined }),
      );
      expect(html).toContain(`data-error-kind="${kind}"`);
      expect(html).toContain(label as string);
      expect(html).toContain("search_documents");
      expect(html).toContain("computed_total=20.00");
      expect(html).toContain("Повторить запрос");
      if (kind === "setup") {
        expect(html).toContain("QURYLYS_CHAT_PROVIDER");
        expect(html).toContain("QURYLYS_CHAT_MODEL_ID");
        expect(html).toContain('href="/docs/DEV_SETUP.md"');
      }
    },
  );
  it("keeps unrelated 503 errors in a generic card and disables retries during another request", () => {
    const html = renderToStaticMarkup(
      createElement(ChatFailure, {
        error: new ApiError(503, { title: "Other outage", status: 503 }),
        retry: () => undefined,
        disabled: true,
      }),
    );
    expect(html).toContain('data-error-kind="other"');
    expect(html).not.toContain("QURYLYS_CHAT_PROVIDER");
    expect(html).toContain('disabled=""');
  });
});


describe.each(["ru", "kk"] as const)("%s numeric verification and timing", (locale) => {
  function panel(verified?: boolean, elapsedMs?: number) {
    const answer = { ...syntheticChat({ message: "q" }, "d"), verified, warnings: ["no_tool_evidence", "grounding_retry"] };
    return renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(AnswerPanel, { answer, elapsedMs })));
  }
  it("warns prominently when numeric grounding replaced the model answer", () => {
    const html = panel(false, 16250);
    expect(html).toContain('data-numeric-verified="false"');
    expect(html).toContain(locale === "ru" ? "Ответ заменён" : "Жауап ауыстырылды");
    expect(html).toContain(locale === "ru" ? "Время ответа" : "Жауап беру уақыты");
    expect(html).toContain("16,3");
    expect(html).not.toContain(locale === "ru" ? "Другое предупреждение" : "Басқа ескерту");
  });
  it("qualifies verified=true as numeric checking rather than factual approval", () => {
    const html = panel(true);
    expect(html).toContain('data-numeric-verified="true"');
    expect(html).toContain(locale === "ru" ? "Это не подтверждает достоверность всего ответа" : "Бұл бүкіл жауаптың дұрыстығын растамайды");
    expect(html).not.toContain(locale === "ru" ? "Время ответа" : "Жауап беру уақыты");
  });
  it("does not claim old APIs or mock responses have passed verification", () => {
    const html = panel();
    expect(html).toContain('data-numeric-verified="unknown"');
    expect(html).toContain(locale === "ru" ? "не сообщён" : "берілмеген");
  });
});
