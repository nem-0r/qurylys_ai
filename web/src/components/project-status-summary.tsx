"use client";
import { useQueries } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import { JOB_STATUSES, type DocumentRecord } from "@/lib/api/types";
import { JOB_BADGES } from "@/lib/status";
import { useI18n } from "./i18n-provider";
import { StatusSummary, type StatusCount } from "./ui/status-summary";

export function ProjectStatusSummary({ documents }: { documents: DocumentRecord[] }) {
  const { t } = useI18n();
  // Only legacy DTOs need histories. Explicit null means no job, never a fallback GET.
  const legacy = documents.filter((document) => document.latest_job === undefined);
  const histories = useQueries({ queries: legacy.map((document) => ({ queryKey: ["jobs", document.id], queryFn: () => api.jobs(document.id) })) });
  const latest = histories.map((query) => query.data?.[0]);
  // Subscribe to the rows' live polls without issuing a second request or timer.
  const knownJobs = latest.filter((job) => job !== undefined);
  const jobs = useQueries({ queries: knownJobs.map((job) => ({ queryKey: ["job", job.id], queryFn: () => api.job(job.id), enabled: false })) });
  const liveById = new Map(knownJobs.map((job, index) => [job.id, jobs[index]]));
  const items: StatusCount[] = JOB_STATUSES.map((status) => ({ key: status, label: t.jobs[status], tone: JOB_BADGES[status].tone, count: 0, live: ["QUEUED", "PROCESSING", "RETRYING"].includes(status) }));
  const noJobs: StatusCount = { key: "none", label: t.projects.noJobs, count: 0, tone: "neutral" };
  const unknown: StatusCount = { key: "unknown", label: t.ui.statusUnavailable, count: 0, tone: "neutral" };
  const historyById = new Map(legacy.map((document, index) => [document.id, { history: histories[index], latest: latest[index] }]));
  documents.forEach((document) => {
    if (document.latest_job !== undefined) {
      const item = items.find((item) => item.key === document.latest_job?.status);
      if (document.latest_job === null) noJobs.count++;
      else if (item) item.count++; else unknown.count++;
      return;
    }
    const { history, latest: initial } = historyById.get(document.id)!;
    const live = liveById.get(initial?.id ?? "");
    if (history.isPending || history.isError || live?.isError) { unknown.count++; return; }
    const job = live?.data ?? initial;
    if (!job) { noJobs.count++; return; }
    const item = items.find((item) => item.key === job.status);
    if (item) item.count++; else unknown.count++;
  });
  return <StatusSummary label={t.ui.documentStatuses} items={[...items, noJobs, unknown]} />;
}
