import type { BadgeTone } from "./status";
import {
  CONDITIONS,
  type ExperimentStatus,
  type ResearchCall,
  type RunProgress,
  type RunStatus,
} from "./api/research-types";
export const EXPERIMENT_BADGES: Record<
  ExperimentStatus,
  { label: string; tone: BadgeTone }
> = {
  draft: { label: "Черновик", tone: "neutral" },
  frozen: { label: "Зафиксирован", tone: "success" },
  superseded: { label: "Заменён", tone: "warning" },
};
export const RUN_BADGES: Record<RunStatus, { label: string; tone: BadgeTone }> =
  {
    planned: { label: "Запланирован", tone: "neutral" },
    in_progress: { label: "Выполняется", tone: "info" },
    paused: { label: "Приостановлен", tone: "warning" },
    incomplete: { label: "Не завершён", tone: "warning" },
    completed: { label: "Завершён", tone: "success" },
    failed: { label: "Ошибка", tone: "danger" },
    cancelled: { label: "Отменён", tone: "neutral" },
  };
export const isLive = (status?: RunStatus) =>
  !!status &&
  ["planned", "in_progress", "paused", "incomplete"].includes(status);
export function outcomeCounts(progress: RunProgress) {
  return {
    pending: progress.by_status.pending,
    started: progress.by_status.started,
    ok: progress.by_outcome.ok ?? 0,
    model_failure:
      (progress.by_outcome.invalid_json ?? 0) +
      (progress.by_outcome.schema_error ?? 0),
    infra_failure: progress.by_outcome.infra_failure ?? 0,
  };
}
/** Terminal is completion of execution, including model/infra failures, never accuracy. */
export function completionMatrix(calls: ResearchCall[], repetitions: number) {
  const unique = [...new Map(calls.map((call) => [call.id, call])).values()];
  return CONDITIONS.map((condition) => ({
    condition,
    cells: Array.from({ length: repetitions }, (_, repetition) => {
      const rows = unique.filter(
        (c) => c.condition === condition && c.repetition_index === repetition,
      );
      return {
        total: rows.length,
        terminal: rows.filter((c) => c.status === "terminal").length,
      };
    }),
  }));
}
export function errorText(error: unknown): string {
  if (error && typeof error === "object" && "problem" in error) {
    const p = error.problem as {
      title?: string;
      detail?: string;
      details?: string[];
      errors?: { loc: string[]; msg: string }[];
    };
    return [
      p.title,
      p.detail,
      ...(p.details ?? []),
      ...(p.errors ?? []).map((e) => `${e.loc.join(".")}: ${e.msg}`),
    ]
      .filter(Boolean)
      .join(" · ");
  }
  return error instanceof Error ? error.message : String(error);
}
