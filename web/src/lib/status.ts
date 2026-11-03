import type { JobStatus } from "./api/types";
import { ru } from "./i18n";
export type BadgeTone = "neutral" | "info" | "success" | "warning" | "danger";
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
    CANCELLED: { label: ru.jobs.CANCELLED, tone: "neutral" },
    RETRYING: { label: ru.jobs.RETRYING, tone: "warning" },
  };
