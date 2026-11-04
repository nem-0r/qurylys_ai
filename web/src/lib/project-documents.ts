import { useQuery } from "@tanstack/react-query";
import { api } from "./api/client";
import type { DocumentRecord } from "./api/types";
import { isActiveJob } from "./jobs";

/** One timer per mounted project list, including indexing after extraction finishes. */
export function projectDocumentsInterval(documents: DocumentRecord[] | undefined): number | false {
  return documents?.some((document) =>
    (document.latest_job && isActiveJob(document.latest_job.status)) || document.index_status === "pending",
  ) ? 2000 : false;
}

export function useProjectDocuments(projectId: string) {
  return useQuery({
    queryKey: ["documents", projectId],
    queryFn: () => api.documents(projectId),
    enabled: !!projectId,
    refetchInterval: (query) => projectDocumentsInterval(query.state.data),
  });
}
