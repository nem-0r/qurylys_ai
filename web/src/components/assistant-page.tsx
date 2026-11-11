"use client";
import { formatDisplayDateTime } from "@/lib/date-time";
import { useI18n } from "./i18n-provider";
import { useEffect, useRef, useState } from "react";
import { Bot, Send } from "lucide-react";
import { chatHistory, useChatMutation } from "@/lib/api/chat";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";
import type { ChatHistoryMessage, ChatAnswer, ChatRequest } from "@/lib/api/chat-types";
import { useWorkspace } from "./providers";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { AnswerPanel, ChatFailure } from "./chat-answer";
import { Button } from "./ui/button";
import { ComponentBoundary } from "./component-boundary";
import { useAccessRefusal } from "./use-access-refusal";

type Turn = { id: string; input: ChatRequest } & (
  | { status: "pending" }
  | { status: "cancelled" }
  | { status: "interrupted" }
  | { status: "answered"; answer: ChatAnswer; elapsedMs: number }
  | { status: "failed"; error: Error }
);
function PendingTurn() {
  const { t } = useI18n();
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const startedAt = Date.now();
    const timer = setInterval(
      () => setElapsed(Math.floor((Date.now() - startedAt) / 1000)),
      1000,
    );
    return () => clearInterval(timer);
  }, []);
  return (
    <p role="status" className="chat-pending">
      {t.assistant.thinking}{" "}
      <span className="tabular-nums">
        {elapsed} {t.assistant.seconds}
      </span>
    </p>
  );
}
function restoreTurns(messages: ChatHistoryMessage[], conversationId: string): Turn[] {
  const users = messages.filter((message) => message.kind === "user");
  return users.map((message): Turn => {
    const terminal = messages.find((event) => event.request_id === message.request_id && event.kind !== "user");
    const base = { id: message.request_id, input: { message: message.text ?? "", conversation_id: conversationId, request_id: message.request_id } };
    if (terminal?.payload.answer) return { ...base, status: "answered", answer: terminal.payload.answer, elapsedMs: terminal.payload.elapsed_ms ?? 0 };
    if (terminal?.payload.problem) {
      const problem = terminal.payload.problem;
      return { ...base, status: "failed", error: new ApiError(problem.status, { ...problem, type: `https://qurylys.local/problems/${problem.slug}` }) };
    }
    return { ...base, status: "interrupted" };
  });
}

export function Conversation({ projectId }: { projectId: string }) {
  const { locale } = useI18n();
  const [draftId] = useState(() => crypto.randomUUID());
  const storageKey = `qurylys-chat-conversation:${projectId}`;
  const [selected, setSelected] = useState<string | null>(() => {
    try { return localStorage.getItem(storageKey); } catch { return null; }
  });
  const [restoring, setRestoring] = useState(() => selected !== null);
  function choose(id: string, persisted: boolean) {
    setSelected(id); setRestoring(persisted);
    try { localStorage.setItem(storageKey, id); } catch { /* Server history remains available. */ }
  }
  const conversations = useInfiniteQuery({
    queryKey: ["chat-conversations", projectId], initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => chatHistory.conversations(projectId, pageParam, signal),
    getNextPageParam: (page) => page.next_cursor ?? undefined, retry: false,
  });
  const choices = conversations.data?.pages.flatMap((page) => page.items) ?? [];
  const conversationId = selected ?? choices[0]?.id ?? draftId;
  const existing = restoring || choices.some((row) => row.id === conversationId);
  const history = useInfiniteQuery({
    queryKey: ["chat-history", projectId, conversationId], initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => chatHistory.messages(projectId, conversationId, pageParam, signal),
    getNextPageParam: (page) => page.next_cursor ?? undefined, enabled: existing, retry: false,
  });
  const conversationsDenied = useAccessRefusal(["chat-conversations", projectId], conversations.error);
  const historyDenied = useAccessRefusal(["chat-history", projectId, conversationId], history.error);
  const copy = locale === "kk"
    ? { history: "Сақталған диалогтар", fresh: "Жаңа диалог", older: "Алдыңғы хабарламалар", more: "Басқа диалогтар", refresh: "Тарихты жаңарту", note: "Тарихты ашу модельді шақырмайды. Әр сұрақ құралдар арқылы қайта тексеріледі; алдыңғы диалог модельге жіберілмейді." }
    : { history: "Сохранённые диалоги", fresh: "Новый диалог", older: "Предыдущие сообщения", more: "Другие диалоги", refresh: "Обновить историю", note: "Открытие истории не вызывает модель. Каждый вопрос заново проверяется инструментами; предыдущий диалог модели не передаётся." };
  if (conversations.isPending) return <Loading />;
  if (conversationsDenied || (conversations.isError && !conversations.data)) return <ErrorState error={conversationsDenied ?? conversations.error} retry={conversations.refetch} />;
  return <>
    <div className="research-controls">
      <label>{copy.history}<select id="assistant-history" name="assistant-history" aria-label={copy.history} value={conversationId} onChange={(event) => choose(event.target.value, true)}>
        {!choices.some((row) => row.id === conversationId) && <option value={conversationId}>{existing ? conversationId : copy.fresh}</option>}
        {choices.map((row) => <option key={row.id} value={row.id} title={row.created_at}>{formatDisplayDateTime(row.created_at, locale)} · {row.id.slice(0, 12)}</option>)}
      </select></label>
      <Button variant="outline" onClick={() => choose(crypto.randomUUID(), false)}>{copy.fresh}</Button>
      <Button variant="ghost" onClick={() => { void conversations.refetch(); if (existing) void history.refetch(); }}>{copy.refresh}</Button>
      {conversations.hasNextPage && <Button variant="ghost" disabled={conversations.isFetching} onClick={() => void conversations.fetchNextPage()}>{copy.more}</Button>}
    </div>
    <p className="small muted">{copy.note}</p>
    {(conversations.isError || (existing && history.isError && history.data && !historyDenied)) && <p className="notice" role="status">{locale === "ru"
      ? "История не обновлена. Показана сохранённая версия; текст нового сообщения и текущий запрос сохранены."
      : "Тарих жаңартылмады. Сақталған нұсқа көрсетілді; жаңа хабарлама мәтіні мен ағымдағы сұрау сақталды."}</p>}
    {conversations.isError && <ErrorState error={conversations.error} retry={conversations.refetch} />}
    {existing && history.isPending ? <Loading /> : existing && (historyDenied || (history.isError && !history.data)) ? <ErrorState error={historyDenied ?? history.error} retry={history.refetch} /> : <>
      {existing && history.isError && <ErrorState error={history.error} retry={history.refetch} />}
      {history.hasNextPage && <Button variant="outline" disabled={history.isFetching} onClick={() => void history.fetchNextPage()}>{copy.older}</Button>}
      <ConversationThread key={conversationId} projectId={projectId} conversationId={conversationId}
        messages={existing ? [...(history.data?.pages ?? [])].reverse().flatMap((page) => page.items) : []}
        onActivity={() => {
          setSelected(conversationId);
          try { localStorage.setItem(storageKey, conversationId); } catch { /* Optional selection memory only. */ }
        }} />
    </>}
  </>;
}

function ConversationThread({ projectId, conversationId, messages, onActivity }: { projectId: string; conversationId: string; messages: ChatHistoryMessage[]; onActivity: () => void }) {
  const { t, locale } = useI18n();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const queryClient = useQueryClient();
  const restored = restoreTurns(messages, conversationId);
  const visibleTurns = [...new Map([...restored, ...turns].map((turn) => [turn.id, turn])).values()];
  const mutation = useChatMutation(projectId);
  // Prevent a second keyboard event before React renders the pending mutation.
  const sending = useRef(false);
  const active = useRef<{ id: string; controller: AbortController } | null>(null);
  useEffect(() => () => { active.current?.controller.abort(); active.current = null; }, []);
  const cancelLabel = locale === "ru" ? "Отменить ожидание" : "Күтуді тоқтату";
  const cancelledLabel = locale === "ru" ? "Ожидание отменено. Обработка на сервере и расходы могут продолжаться." : "Күту тоқтатылды. Сервердегі өңдеу мен шығындар жалғасуы мүмкін.";
  function cancel() {
    if (!active.current) return;
    const { id, controller } = active.current;
    active.current = null;
    controller.abort();
    sending.current = false;
    mutation.reset();
    setTurns((current) => current.map((turn) => turn.id === id ? { id, input: turn.input, status: "cancelled" } : turn));
  }
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);
  function send(input: ChatRequest) {
    if (sending.current) return;
    sending.current = true;
    onActivity();
    const id = crypto.randomUUID();
    const request = { ...input, conversation_id: conversationId, request_id: id };
    const controller = new AbortController();
    active.current = { id, controller };
    const isCurrent = () => active.current?.controller === controller && !controller.signal.aborted;
    const pending: Turn = { id, input: request, status: "pending" };
    setTurns((current) => [...current, pending]);
    // send runs only from submit/retry event handlers; timestamp is never read during render.
    // eslint-disable-next-line react-hooks/purity
    const startedAt = performance.now();
    mutation.mutate({ input: request, signal: controller.signal }, {
      onSuccess: (answer) => {
        if (!isCurrent()) return;
        const elapsedMs = Math.max(0, performance.now() - startedAt);
        setTurns((current) =>
          current.map((turn) =>
            turn.id === id ? { id, input: request, status: "answered", answer, elapsedMs } : turn,
          ),
        );
      },
      onError: (error) => {
        if (!isCurrent()) return;
        setTurns((current) =>
          current.map((turn) =>
            turn.id === id ? { id, input: request, status: "failed", error } : turn,
          ),
        );
      },
      onSettled: () => {
        if (!isCurrent()) return;
        active.current = null;
        sending.current = false;
        void queryClient.invalidateQueries({ queryKey: ["chat-conversations", projectId] });
        void queryClient.invalidateQueries({ queryKey: ["chat-history", projectId, conversationId] });
      },
    });
  }
  function submit(e: React.SubmitEvent<HTMLFormElement>) {
    e.preventDefault();
    const message = draft.trim();
    if (!message || sending.current) return;
    setDraft("");
    send({ message, conversation_id: conversationId });
  }
  return (
    <div className="chat-layout assistant-conversation">
      <section className="chat-panel" aria-label={t.assistant.title}>
        <div
          className="chat-messages"
          role="log"
          aria-label={t.assistant.title}
          aria-live="polite"
        >
          {!visibleTurns.length ? (
            <div className="chat-empty">
              <span className="assistant-mark">
                <Bot size={28} strokeWidth={1.3} />
              </span>
              <h2>{t.assistant.empty}</h2>
              <p className="muted">{t.assistant.hint}</p>
            </div>
          ) : (
            visibleTurns.map((turn) => (
              <div className="chat-turn" key={turn.id}>
                <article className="chat-message chat-user">
                  <div className="message-label">{t.assistant.you}</div>
                  <p>{turn.input.message}</p>
                </article>
                <article className="chat-message chat-assistant">
                  {turn.status === "pending" ? (
                    <>
                      <PendingTurn />
                      <Button variant="outline" size="sm" onClick={cancel}>{cancelLabel}</Button>
                      <p className="muted">{locale === "ru" ? "Отмена остановит ожидание в браузере. Сервер может продолжить обработку и расход бюджета." : "Тоқтату браузердегі күтуді аяқтайды. Сервер өңдеуді және бюджетті жұмсауды жалғастыруы мүмкін."}</p>
                    </>
                  ) : turn.status === "answered" ? (
                    <AnswerPanel answer={turn.answer} elapsedMs={turn.elapsedMs} />
                  ) : turn.status === "interrupted" ? (
                    <div className="chat-notice" role="note">
                      <p>{locale === "ru" ? "Результат этого запроса пока не записан. Обновите историю. Повтор создаст новый запрос и может повторно расходовать бюджет." : "Бұл сұраудың нәтижесі әлі жазылмаған. Тарихты жаңартыңыз. Қайталау жаңа сұрау жасайды және бюджетті қайта жұмсауы мүмкін."}</p>
                      {/* send is called only by this click handler; it never reads refs during render. */}
                      {/* eslint-disable-next-line react-hooks/refs */}
                      <Button variant="outline" disabled={mutation.isPending} onClick={() => send({ message: turn.input.message })}>{t.assistant.retry}</Button>
                    </div>
                  ) : turn.status === "cancelled" ? (
                    <p role="status" className="chat-notice">{cancelledLabel}</p>
                  ) : (
                    <ChatFailure
                      error={turn.error}
                      retry={() => send(turn.input)}
                      disabled={mutation.isPending}
                    />
                  )}
                </article>
              </div>
            ))
          )}
          <div ref={bottom} />
        </div>
        <form className="chat-composer" onSubmit={submit}>
          <div className="chat-composer-input">
            <label className="sr-only" htmlFor="message">
              {t.assistant.placeholder}
            </label>
            <textarea
              id="message"
              name="message"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              aria-describedby="composer-hint"
              placeholder={t.assistant.placeholder}
              required
              maxLength={4000}
            />
            <p className="muted" id="composer-hint">
              {t.assistant.composerHint}
            </p>
            <p className="muted">{t.assistant.turnHint}</p>
          </div>
          <Button
            type="submit"
            size="icon"
            disabled={!draft.trim() || mutation.isPending}
            aria-label={t.assistant.send}
          >
            <Send size={17} />
          </Button>
        </form>
      </section>
    </div>
  );
}
export function AssistantPage() {
  const { t } = useI18n();
  const workspace = useWorkspace();
  return (
    <>
      <PageHeading
        title={t.assistant.title}
        description={t.assistant.subtitle}
      />
      {workspace.isPending ? (
        <Loading />
      ) : workspace.isError ? (
        <ErrorState retry={workspace.refetch} />
      ) : !workspace.projectId ? (
        <Empty title={t.common.noProject} />
      ) : (
        <ComponentBoundary key={workspace.projectId}>
          <Conversation projectId={workspace.projectId} />
        </ComponentBoundary>
      )}
    </>
  );
}
