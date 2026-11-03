import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { Job } from "./types";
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
export function useJob(id?: string, initialData?: Job) {
  return useQuery({
    queryKey: ["job", id],
    queryFn: () => api.job(id!),
    enabled: !!id,
    initialData,
    refetchInterval: (q) =>
      jobPollInterval(q.state.data, q.state.dataUpdateCount),
    retry: 2,
    retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 30000),
  });
}
