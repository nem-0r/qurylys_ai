"use client";
import Link from "next/link";
import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useJob } from "@/lib/api/polling";
import type { Job } from "@/lib/api/types";
import { JobBadge } from "./ui/badge";
import { ApiProblem } from "./api-problem";
export function JobProgress({ initial }: { initial: Job }) {
  const query = useJob(initial.id, initial);
  const client = useQueryClient();
  const job = query.data ?? initial;
  useEffect(() => {
    if (["COMPLETED", "PARTIALLY_COMPLETED"].includes(job.status)) {
      void client.invalidateQueries({ queryKey: ["fields", job.document_id] });
      void client.invalidateQueries({ queryKey: ["pages", job.document_id] });
    }
  }, [client, job.status, job.document_id]);
  return (
    <div aria-live="polite">
      <JobBadge status={job.status} />
      {job.status === "COMPLETED" && job.document_id && (
        <>
          {" "}
          <Link
            className="text-link"
            href={`/analyzer?document=${encodeURIComponent(job.document_id)}`}
          >
            Открыть анализатор
          </Link>
        </>
      )}
      {job.error && (
        <p className="error">
          {job.error.category}: {job.error.message}
        </p>
      )}
      <ApiProblem error={query.error} />
    </div>
  );
}
