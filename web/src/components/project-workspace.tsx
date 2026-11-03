"use client";
import Link from "next/link";
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api/client";
import { JOB_STATUSES } from "@/lib/api/types";
import { ru } from "@/lib/i18n";
import { PageHeading, ErrorState, Loading } from "./feedback";
import { useWorkspace } from "./providers";
import { UploadDropzone } from "./upload-dropzone";
import { DocumentsList } from "./documents-list";
import { JobBadge } from "./ui/badge";
export function ProjectWorkspace({ id }: { id: string }) {
  const { setProjectId } = useWorkspace();
  useEffect(() => setProjectId(id), [id, setProjectId]);
  const query = useQuery({
    queryKey: ["project", id],
    queryFn: () => api.project(id),
  });
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState retry={query.refetch} error={query.error} />;
  return (
    <>
      <Link className="back-link" href="/projects">
        <ArrowLeft size={15} />
        {ru.common.back}
      </Link>
      <PageHeading
        eyebrow={ru.projects.workspace}
        title={query.data.name}
        description={query.data.description || ru.projects.subtitle}
      />
      <DocumentsList projectId={id} />
      <UploadDropzone projectId={id} />
      <details className="status-reference">
        <summary>{ru.projects.pipeline}</summary>
        <div className="badge-row">
          {JOB_STATUSES.map((status) => (
            <JobBadge key={status} status={status} />
          ))}
        </div>
      </details>
    </>
  );
}
