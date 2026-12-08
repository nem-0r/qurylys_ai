"use client";
import { useEffect, useRef, useState } from "react";
import { annotationApi } from "@/lib/api/annotation";
import { annotationCopy } from "@/lib/annotation-copy";
import { AnnotationProblem } from "./annotation-problem";
import { useI18n } from "./i18n-provider";
import { Button } from "./ui/button";

export function AnnotationExport({ taskId, readBlocked = false }: { taskId: string; readBlocked?: boolean }) {
  return <TaskExport key={taskId} taskId={taskId} readBlocked={readBlocked} />;
}

function TaskExport({ taskId, readBlocked }: { taskId: string; readBlocked: boolean }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const transfer = useRef<AbortController | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => () => { transfer.current?.abort(); }, []);
  useEffect(() => { if (readBlocked) transfer.current?.abort(); }, [readBlocked]);

  async function download() {
    if (readBlocked || transfer.current) return;
    const controller = new AbortController();
    transfer.current = controller;
    setPending(true);
    setError(null);
    try {
      const blob = await annotationApi.export(taskId, controller.signal);
      // A completed response may race navigation or an access refusal.
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      try {
        link.href = url;
        link.download = `annotation-${taskId.replace(/[^a-zA-Z0-9-]/g, "_")}.jsonl`;
        document.body.append(link);
        link.click();
      } finally {
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 0);
      }
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure);
    } finally {
      if (transfer.current === controller) transfer.current = null;
      setPending(false);
    }
  }
  return <div className="ann-export" aria-busy={pending}>
    <p className="muted">{copy.exportHint}</p>
    <Button type="button" variant="outline" disabled={pending || readBlocked} onClick={() => void download()}>{copy.exportJsonl}</Button>
    {pending && <p role="status">{copy.exportPending}</p>}
    <AnnotationProblem error={error} />
  </div>;
}
