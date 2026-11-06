"use client";
import { useI18n } from "./i18n-provider";
import { enumLabel } from "@/lib/enum-label";
import Link from "next/link";
import { Popover } from "radix-ui";
import { X } from "lucide-react";
import type {
  ChatAnswer,
  Citation,
  ToolTraceEntry,
} from "@/lib/api/chat-types";
import { ApiError } from "@/lib/api/client";
import { apiErrorCopy } from "@/lib/api-error-copy";
import {
  chatErrorKind,
  citationHref,
  publicAnswer,
  warningText,
} from "@/lib/chat";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export function CitationChip({ citation }: { citation: Citation }) {
  const { t } = useI18n();
  if (citation.kind === "document") {
    const href = citationHref(citation);
    const label = `${citation.ref} · ${citation.title || t.assistant.source}${citation.page_no ? ` · ${t.validation.page} ${citation.page_no}` : ""}`;
    return href ? (
      <Link className="citation-chip" href={href}>
        {label}
      </Link>
    ) : (
      <span
        className="citation-chip muted"
        title={t.assistant.missingDocument}
      >
        {label} · {t.assistant.missingDocument}
      </span>
    );
  }
  return (
    <Popover.Root>
      <Popover.Trigger className="citation-chip">
        {citation.ref} · {t.assistant.norm} ·{" "}
        {citation.clause_id || t.assistant.missingClause}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="citation-popover"
          sideOffset={8}
          collisionPadding={16}
          aria-label={t.assistant.norm}
        >
          <strong>{citation.clause_id || t.assistant.missingClause}</strong>
          <p>{citation.title || t.assistant.missingTitle}</p>
          <Popover.Close
            className="button button-ghost"
            aria-label={t.assistant.close}
          >
            <X size={16} />
          </Popover.Close>
          <Popover.Arrow className="citation-popover-arrow" />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

export function ToolTimeline({ trace }: { trace: ToolTraceEntry[] }) {
  const { t } = useI18n();
  return (
    <details className="chat-trace">
      <summary>
        {t.assistant.trace} · {trace.length}
      </summary>
      {!trace.length ? (
        <p className="muted">{t.assistant.noTrace}</p>
      ) : (
        <ol className="tool-timeline">
          {trace.map((entry, index) => (
            <li className="tool-call" key={index}>
              <div className="tool-heading">
                <code>
                  {index + 1}. {entry.tool}
                </code>
                <Badge
                  tone={
                    entry.status === "ok"
                      ? "success"
                      : entry.status === "error" || entry.status === "rejected"
                        ? "danger"
                        : "neutral"
                  }
                >
                  {enumLabel(t.assistant.statuses, entry.status, t.ui.unknownStatus)}
                </Badge>
                <span className="muted">
                  {entry.duration_ms} {t.assistant.duration}
                </span>
              </div>
              {entry.tool === "calculate_boq_line" && (
                <div className="deterministic-label">
                  <Badge tone="info">{t.assistant.deterministic}</Badge>
                </div>
              )}
              <h3>{t.assistant.args}</h3>
              <pre>{JSON.stringify(entry.args, null, 2)}</pre>
              <h3>{t.assistant.result}</h3>
              <p className="tool-summary">
                {publicAnswer(entry.result_summary)}
              </p>
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}

const answerCopy = {
  ru: { title: "Ответ ассистента", elapsed: "Время ответа", checked: "Проверка чисел пройдена", unchecked: "Ответ заменён: числа не подтверждены инструментами", unknown: "Результат проверки чисел не сообщён", scope: "Проверяются только числа из результатов инструментов. Это не подтверждает достоверность всего ответа." },
  kk: { title: "Көмекшінің жауабы", elapsed: "Жауап беру уақыты", checked: "Сандарды тексеру сәтті өтті", unchecked: "Жауап ауыстырылды: сандар құралдармен расталмады", unknown: "Сандарды тексеру нәтижесі берілмеген", scope: "Тек құралдар нәтижелеріндегі сандар тексеріледі. Бұл бүкіл жауаптың дұрыстығын растамайды." },
};
export function AnswerPanel({ answer, elapsedMs }: { answer: ChatAnswer; elapsedMs?: number }) {
  const { t, locale } = useI18n();
  const copy = answerCopy[locale];
  return (
    <div className="answer-panel">
      <div className="message-label">{copy.title}</div>
      <div className="chat-notice" role="note" data-numeric-verified={String(answer.verified ?? "unknown")}>
        <Badge tone={answer.verified === false ? "warning" : answer.verified === true ? "info" : "neutral"}>
          {answer.verified === false ? copy.unchecked : answer.verified === true ? copy.checked : copy.unknown}
        </Badge>
        <p>{copy.scope}</p>
      </div>
      <p className="answer-text">{publicAnswer(answer.answer)}</p>
      {!!answer.citations.length && (
        <nav className="citation-chips" aria-label={t.assistant.citations}>
          {answer.citations.map((citation, index) => (
            <CitationChip
              citation={citation}
              key={`${citation.ref}-${index}`}
            />
          ))}
        </nav>
      )}
      {!!answer.warnings.length && (
        <div className="chat-warnings" role="note">
          {answer.warnings.map((warning, index) => (
            <p className="chat-notice" key={index}>
              {warningText(warning, t, locale)}
            </p>
          ))}
        </div>
      )}
      <ToolTimeline trace={answer.tool_trace} />
      <dl className="chat-usage">
        {elapsedMs !== undefined && Number.isFinite(elapsedMs) && elapsedMs >= 0 && (
          <div><dt>{copy.elapsed}</dt><dd>{/* Both UI languages use a decimal comma, independent of host ICU data. */ new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(elapsedMs / 1000)} {t.assistant.seconds}</dd></div>
        )}
        <div>
          <dt>{t.assistant.modelId}</dt>
          <dd>{answer.model}</dd>
        </div>
        <div>
          <dt>{t.assistant.calls}</dt>
          <dd>{answer.usage.model_calls}</dd>
        </div>
        <div>
          <dt>{t.assistant.inputTokens}</dt>
          <dd>{answer.usage.input_tokens}</dd>
        </div>
        <div>
          <dt>{t.assistant.outputTokens}</dt>
          <dd>{answer.usage.output_tokens}</dd>
        </div>
        <div>
          <dt>{t.assistant.cost}</dt>
          <dd>{answer.usage.cost_usd}</dd>
        </div>
      </dl>
    </div>
  );
}

export function ChatFailure({
  error,
  retry,
  disabled,
}: {
  error: unknown;
  retry: () => void;
  disabled?: boolean;
}) {
  const { t, locale } = useI18n();
  const kind = chatErrorKind(error);
  const problem = error instanceof ApiError ? error.problem : undefined;
  return (
    <div className="chat-failure" data-error-kind={kind}>
      <div
        className={
          kind === "setup" || kind === "budget"
            ? "chat-notice"
            : "chat-error-card"
        }
        role="alert"
      >
        <h3>
          {kind === "setup"
            ? t.assistant.setupTitle
            : kind === "budget"
              ? t.assistant.budgetTitle
              : kind === "unavailable"
                ? t.assistant.unavailableTitle
                : t.assistant.errorTitle}
        </h3>
        {kind === "setup" ? (
          <>
            <p>{t.assistant.setupHint}</p>
            <a href="/docs/DEV_SETUP.md" target="_blank" rel="noreferrer">
              {t.assistant.setupDocs}
            </a>
          </>
        ) : kind === "budget" ? (
          <p>{t.assistant.budgetHint}</p>
        ) : (
          <>
            <p>
              {kind === "unavailable"
                ? t.assistant.unavailableHint
                : apiErrorCopy(problem, locale)}
            </p>
          </>
        )}
        {problem?.request_id && (
          <p className="muted">Request ID: {problem.request_id}</p>
        )}
        <Button variant="outline" size="sm" onClick={retry} disabled={disabled}>
          {t.assistant.retry}
        </Button>
      </div>
      {problem?.model && (
        <p className="muted">
          {t.assistant.modelId}: {problem.model}
        </p>
      )}
      {!!problem?.tool_trace?.length && (
        <ToolTimeline trace={problem.tool_trace} />
      )}
    </div>
  );
}
