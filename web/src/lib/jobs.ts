import type { QueryClient } from "@tanstack/react-query";
import { api } from "./api/client";
import type { Job, JobStatus } from "./api/types";

export function isActiveJob(status: JobStatus): boolean {
  return ["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(status);
}

export function canCancelJob(job: Job): boolean {
  return isActiveJob(job.status) && !job.cancel_requested;
}

/** A completed HTTP mutation must not be overwritten by an older in-flight poll. */
export async function cacheJob(client: QueryClient, job: Job, prepend = false) {
  await Promise.all([
    client.cancelQueries({ queryKey: ["job", job.id], exact: true }),
    ...(job.document_id ? [client.cancelQueries({ queryKey: ["jobs", job.document_id], exact: true })] : []),
  ]);
  client.setQueryData(["job", job.id], job);
  if (job.document_id) {
    client.setQueryData<Job[]>(["jobs", job.document_id], (previous) =>
      prepend ? [job, ...(previous ?? []).filter((item) => item.id !== job.id)] :
        previous?.map((item) => item.id === job.id ? job : item),
    );
  }
}

export async function refreshJobDocument(client: QueryClient, documentId: string) {
  await Promise.all(["jobs", "document", "fields", "pages", "boq-lines"].map((key) =>
    client.invalidateQueries({ queryKey: [key, documentId] }),
  ));
}

export async function cancelDocumentJob(client: QueryClient, job: Job): Promise<Job> {
  try {
    const updated = await api.cancelJob(job.id);
    await cacheJob(client, updated);
    return updated;
  } finally {
    // A 409 or lost response may mean the worker won the race. Read authoritative
    // state on every outcome; never replay the POST or invent CANCELLED locally.
    await Promise.all([
      client.invalidateQueries({ queryKey: ["job", job.id], exact: true }),
      ...(job.document_id ? [refreshJobDocument(client, job.document_id)] : []),
    ]);
  }
}
