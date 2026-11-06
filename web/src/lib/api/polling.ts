import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { DocumentRecord, Job } from "./types";
export function jobPollInterval(
  job: Job | undefined,
  updates: number,
): number | false {
  if (
    job &&
    ["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(
      job.status,
    )
  )
    return false;
  return Math.min(1000 * 2 ** Math.min(Math.max(updates - 1, 0), 5), 30000);
}
/** Shared by the row panel and upload receipt; a status change reloads persisted stages. */
export function useProjectJob(latest?: NonNullable<DocumentRecord["latest_job"]>) {
  return useQuery({
    queryKey: ["project-job-details", latest?.id, latest?.status],
    queryFn: () => api.job(latest!.id),
    enabled: !!latest,
    staleTime: Infinity,
  });
}
export function useJob(id?: string, initialData?: Job, projectId?: string) {
  // An upload receipt observes the list's aggregate without creating another timer.
  const documents = useQuery<DocumentRecord[]>({ queryKey: ["documents", projectId], queryFn: () => api.documents(projectId!), enabled: false });
  const aggregate = projectId ? documents.data?.find((document) => document.latest_job?.id === id)?.latest_job : undefined;
  const details = useProjectJob(aggregate ?? undefined);
  const query = useQuery({
    queryKey: ["job", id],
    queryFn: () => api.job(id!),
    enabled: !!id && !aggregate,
    initialData,
    refetchInterval: (q) =>
      aggregate ? false : jobPollInterval(q.state.data, q.state.dataUpdateCount),
    retry: 2,
    retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 30000),
  });
  if (aggregate) return {
    ...details,
    data: { ...initialData, ...details.data, ...aggregate } as Job,
  };
  return query;
}
