"use client";
import { useEffect, useRef, useState } from "react";
import { Bot, Send } from "lucide-react";
import { useChatMutation } from "@/lib/api/chat";
import type { ChatAnswer, ChatRequest } from "@/lib/api/chat-types";
import { ru } from "@/lib/i18n";
import { useWorkspace } from "./providers";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { AnswerPanel, ChatFailure } from "./chat-answer";
import { Button } from "./ui/button";

type Turn = { id: string; input: ChatRequest } & (
  | { status: "pending" }
  | { status: "answered"; answer: ChatAnswer }
  | { status: "failed"; error: Error }
);
function PendingTurn() {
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
      {ru.assistant.thinking}{" "}
      <span className="tabular-nums">
        {elapsed} {ru.assistant.seconds}
      </span>
    </p>
  );
}
export function Conversation({ projectId }: { projectId: string }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [conversationId] = useState(() => crypto.randomUUID());
  const mutation = useChatMutation(projectId);
  // Prevent a second keyboard event before React renders the pending mutation.
  const sending = useRef(false);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);
  function send(input: ChatRequest, retryId?: string) {
    if (sending.current) return;
    sending.current = true;
    const id = retryId ?? crypto.randomUUID();
    const pending: Turn = { id, input, status: "pending" };
    setTurns((current) =>
      retryId
        ? current.map((turn) => (turn.id === id ? pending : turn))
        : [...current, pending],
    );
    mutation.mutate(input, {
      onSuccess: (answer) =>
        setTurns((current) =>
          current.map((turn) =>
            turn.id === id ? { id, input, status: "answered", answer } : turn,
          ),
        ),
      onError: (error) =>
        setTurns((current) =>
          current.map((turn) =>
            turn.id === id ? { id, input, status: "failed", error } : turn,
          ),
        ),
      onSettled: () => {
        sending.current = false;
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
      <section className="chat-panel" aria-label={ru.assistant.title}>
        <div
          className="chat-messages"
          role="log"
          aria-label={ru.assistant.title}
          aria-live="polite"
        >
          {!turns.length ? (
            <div className="chat-empty">
              <span className="assistant-mark">
                <Bot size={28} strokeWidth={1.3} />
              </span>
              <h2>{ru.assistant.empty}</h2>
              <p className="muted">{ru.assistant.hint}</p>
            </div>
          ) : (
            turns.map((turn) => (
              <div className="chat-turn" key={turn.id}>
                <article className="chat-message chat-user">
                  <div className="message-label">{ru.assistant.you}</div>
                  <p>{turn.input.message}</p>
                </article>
                <article className="chat-message chat-assistant">
                  {turn.status === "pending" ? (
                    <PendingTurn />
                  ) : turn.status === "answered" ? (
                    <AnswerPanel answer={turn.answer} />
                  ) : (
                    <ChatFailure
                      error={turn.error}
                      retry={() => send(turn.input, turn.id)}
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
              {ru.assistant.placeholder}
            </label>
            <textarea
              id="message"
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
              placeholder={ru.assistant.placeholder}
              required
              maxLength={4000}
            />
            <p className="muted" id="composer-hint">
              {ru.assistant.composerHint}
            </p>
            <p className="muted">{ru.assistant.turnHint}</p>
          </div>
          <Button
            type="submit"
            size="icon"
            disabled={!draft.trim() || mutation.isPending}
            aria-label={ru.assistant.send}
          >
            <Send size={17} />
          </Button>
        </form>
      </section>
    </div>
  );
}
export function AssistantPage() {
  const workspace = useWorkspace();
  return (
    <>
      <PageHeading
        title={ru.assistant.title}
        description={ru.assistant.subtitle}
      />
      {workspace.isPending ? (
        <Loading />
      ) : workspace.isError ? (
        <ErrorState retry={workspace.refetch} />
      ) : !workspace.projectId ? (
        <Empty title={ru.common.noProject} />
      ) : (
        <Conversation
          key={workspace.projectId}
          projectId={workspace.projectId}
        />
      )}
    </>
  );
}
