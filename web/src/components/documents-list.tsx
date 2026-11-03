"use client";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, FileText } from "lucide-react";
import { api } from "@/lib/api/client";
import { ru } from "@/lib/i18n";
import type { DocumentRecord } from "@/lib/api/types";
import { JobBadge } from "./ui/badge";
import { Empty, ErrorState, Loading } from "./feedback";
function DocumentRow({ document }: { document: DocumentRecord }) {
  const jobs = useQuery({
    queryKey: ["jobs", document.id],
    queryFn: () => api.jobs(document.id),
    refetchInterval: (query) =>
      query.state.data?.some((j) =>
        ["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(j.status),
      )
        ? 5000
        : false,
  });
  const latest = jobs.data?.at(-1);
  return (
    <tr>
      <td>
        <Link
          className="project-name"
          href={`/analyzer?document=${document.id}`}
        >
          <span className="file-icon">
            <FileText size={19} />
          </span>
          <span>
            <strong>{document.name}</strong>
            <small>{ru.projects[document.kind]} · PDF</small>
          </span>
        </Link>
      </td>
      <td>{ru.languages[document.language]}</td>
      <td>
        {jobs.isError ? (
          <span className="error">{ru.common.error}</span>
        ) : latest ? (
          <JobBadge status={latest.status} />
        ) : (
          <span className="muted">
            {jobs.isPending ? ru.common.loading : ru.projects.noJobs}
          </span>
        )}
      </td>
      <td>
        <Link
          className="table-link"
          href={`/analyzer?document=${document.id}`}
          aria-label={`${ru.common.open}: ${document.name}`}
        >
          <ArrowUpRight size={17} />
        </Link>
      </td>
    </tr>
  );
}
export function DocumentsList({ projectId }: { projectId: string }) {
  const query = useQuery({
    queryKey: ["documents", projectId],
    queryFn: () => api.documents(projectId),
    enabled: !!projectId,
  });
  return (
    <div className="panel">
      <div className="panel-toolbar">
        <h2>{ru.common.documents}</h2>
        <span className="count">{query.data?.length ?? "—"}</span>
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState retry={query.refetch} />
      ) : !query.data.length ? (
        <Empty title={ru.projects.documentsEmpty} />
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{ru.common.name}</th>
                <th>{ru.common.language}</th>
                <th>{ru.common.status}</th>
                <th>
                  <span className="sr-only">{ru.common.actions}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {query.data.map((doc) => (
                <DocumentRow key={doc.id} document={doc} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
