"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, FileText } from "lucide-react";
import { api } from "@/lib/api/client";
import type { DocumentRecord } from "@/lib/api/types";
import { ProjectStatusSummary } from "./project-status-summary";
import { JobProgress } from "./job-progress";
import { Empty, ErrorState, Loading } from "./feedback";
function DocumentRow({ document }: { document: DocumentRecord }) {
  const { t } = useI18n();
  const jobs = useQuery({
    queryKey: ["jobs", document.id],
    queryFn: () => api.jobs(document.id),
  });
  const latest = jobs.data?.[0];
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
            <strong>{document.filename_original}</strong>
            <small>
              {{ contract: t.projects.contract, boq: t.projects.boq }[
                document.doc_type
              ] ?? document.doc_type}{" "}
              · PDF
            </small>
          </span>
        </Link>
      </td>
      <td>
        {t.languages[document.language as keyof typeof t.languages] ??
          document.language}
      </td>
      <td>
        {jobs.isError ? (
          <span className="error">{t.common.error}</span>
        ) : latest ? (
          <JobProgress initial={latest} />
        ) : (
          <span className="muted">
            {jobs.isPending ? t.common.loading : t.projects.noJobs}
          </span>
        )}
      </td>
      <td>
        <Link
          className="table-link"
          href={`/analyzer?document=${document.id}`}
          aria-label={`${t.common.open}: ${document.filename_original}`}
        >
          <ArrowUpRight size={17} />
        </Link>
      </td>
    </tr>
  );
}
export function DocumentsList({ projectId }: { projectId: string }) {
  const { t, formatLocale } = useI18n();
  const query = useQuery({
    queryKey: ["documents", projectId],
    queryFn: () => api.documents(projectId),
    enabled: !!projectId,
  });
  return (
    <div className="panel">
      <div className="panel-toolbar">
        <h2>{t.common.documents}</h2>
        <span className="count">{query.data?.length.toLocaleString(formatLocale) ?? "—"}</span>
      </div>
      {query.data && !query.isError && <ProjectStatusSummary documents={query.data} />}
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState retry={query.refetch} error={query.error} />
      ) : !query.data.length ? (
        <Empty title={t.projects.documentsEmpty} />
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{t.common.name}</th>
                <th>{t.common.language}</th>
                <th>{t.common.status}</th>
                <th>
                  <span className="sr-only">{t.common.actions}</span>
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
