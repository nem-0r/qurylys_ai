"use client";
import Link from "next/link";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Bot, Code2, Send, Terminal } from "lucide-react";
import { api } from "@/lib/api/client";
import type { ChatMessage } from "@/lib/api/types";
import { ru } from "@/lib/i18n";
import { useWorkspace } from "./providers";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
function Conversation({ projectId }: { projectId: string }) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const mutation = useMutation({
    mutationFn: (message: string) => api.chat(projectId, message),
    onSuccess: (message) => setMessages((current) => [...current, message]),
  });
  const tools = messages.flatMap((m) => m.tools ?? []);
  function submit(e: React.SubmitEvent<HTMLFormElement>) {
    e.preventDefault();
    const message = draft.trim();
    if (!message || mutation.isPending) return;
    setMessages((current) => [
      ...current,
      { id: crypto.randomUUID(), role: "user", content: message },
    ]);
    setDraft("");
    mutation.mutate(message);
  }
  return (
    <div className="chat-layout">
      <section className="chat-panel">
        <div className="chat-messages" aria-live="polite">
          {!messages.length ? (
            <div className="chat-empty">
              <span className="assistant-mark">
                <Bot size={28} strokeWidth={1.3} />
              </span>
              <h2>{ru.assistant.empty}</h2>
              <p className="muted">{ru.assistant.hint}</p>
            </div>
          ) : (
            messages.map((message) => (
              <article
                key={message.id}
                className={`chat-message chat-${message.role}`}
              >
                <div className="message-label">
                  {message.role === "user"
                    ? ru.assistant.you
                    : ru.assistant.model}
                </div>
                <p>{message.content}</p>
                {!!message.sources?.length && (
                  <div className="source-links">
                    {message.sources.map((source, index) => (
                      <Link
                        key={`${source.document_id}-${source.field_id}`}
                        href={`/analyzer?document=${source.document_id}&field=${source.field_id}`}
                      >
                        {ru.assistant.source} {index + 1}
                      </Link>
                    ))}
                  </div>
                )}
              </article>
            ))
          )}
          {mutation.isPending && (
            <p role="status" className="muted">
              {ru.assistant.thinking}
            </p>
          )}
          {mutation.isError && (
            <ErrorState retry={() => mutation.mutate(mutation.variables)} />
          )}
        </div>
        <form className="chat-composer" onSubmit={submit}>
          <label className="sr-only" htmlFor="message">
            {ru.assistant.placeholder}
          </label>
          <textarea
            id="message"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={ru.assistant.placeholder}
            required
            maxLength={8000}
          />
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
      <aside className="trace-panel">
        <div className="panel-toolbar">
          <h2>
            <Terminal size={16} />
            {ru.assistant.trace}
          </h2>
        </div>
        {!tools.length ? (
          <div className="trace-empty">
            <Code2 size={24} />
            <p>{ru.assistant.traceHint}</p>
          </div>
        ) : (
          tools.map((tool) => (
            <article className="tool-call" key={tool.id}>
              <div className="tool-heading">
                <code>{tool.name}</code>
                <Badge
                  tone={
                    tool.status === "failed"
                      ? "danger"
                      : tool.status === "completed"
                        ? "success"
                        : "info"
                  }
                >
                  {ru.assistant.statuses[tool.status]}
                </Badge>
              </div>
              <h3>{ru.assistant.args}</h3>
              <pre>{JSON.stringify(tool.args, null, 2)}</pre>
              <h3>{ru.assistant.result}</h3>
              <pre>{JSON.stringify(tool.result, null, 2)}</pre>
            </article>
          ))
        )}
      </aside>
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
