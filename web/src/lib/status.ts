import type { JobStatus } from "./api/types";
import { ru } from "./i18n";
export const STATUS_TONES = ["success", "info", "warning", "danger", "neutral", "muted"] as const;
export type BadgeTone = (typeof STATUS_TONES)[number];
export function statusTone(tones: Readonly<Record<string, BadgeTone>>, value: string): BadgeTone {
  return Object.hasOwn(tones, value) ? tones[value] : "neutral";
}
export const JOB_BADGES: Record<JobStatus, { label: string; tone: BadgeTone }> =
  {
    PENDING: { label: ru.jobs.PENDING, tone: "neutral" },
    QUEUED: { label: ru.jobs.QUEUED, tone: "info" },
    PROCESSING: { label: ru.jobs.PROCESSING, tone: "info" },
    COMPLETED: { label: ru.jobs.COMPLETED, tone: "success" },
    PARTIALLY_COMPLETED: {
      label: ru.jobs.PARTIALLY_COMPLETED,
      tone: "warning",
    },
    FAILED: { label: ru.jobs.FAILED, tone: "danger" },
    CANCELLED: { label: ru.jobs.CANCELLED, tone: "muted" },
    RETRYING: { label: ru.jobs.RETRYING, tone: "warning" },
  };

export const FINDING_TONES = {
  open: "warning", confirmed: "warning", dismissed: "muted", resolved_by_correction: "success",
} as const;
export const VALIDATION_TONES = { ok: "success", warning: "warning", error: "danger", unchecked: "neutral" } as const;
export const VALIDATION_RUN_TONES: Record<string, BadgeTone> = { running: "info", completed: "success", failed: "danger" };
export const CALL_TONES: Record<string, BadgeTone> = {
  pending: "neutral", started: "info", terminal: "neutral", ok: "success",
  invalid_json: "danger", schema_error: "danger", infra_failure: "danger", model_failure: "danger",
};
