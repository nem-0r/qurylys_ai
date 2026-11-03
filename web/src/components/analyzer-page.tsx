"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { useJob } from "@/lib/api/polling";
import { ApiProblem } from "./api-problem";
import { api } from "@/lib/api/client";
import type { PdfEvidence } from "@/lib/bbox";
import {
  citationEvidence,
  citationLocation,
  type CitationLocation,
} from "@/lib/chat";
import { ru } from "@/lib/i18n";
import { PdfViewer } from "./pdf-viewer";
import { useWorkspace } from "./providers";
import { FieldCard } from "./field-card";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Button } from "./ui/button";
function AnalyzerDocument({
  id,
  fieldId,
  source,
}: {
  id: string;
  fieldId: string | null;
  source: CitationLocation;
}) {
  const client = useQueryClient();
  const reprocess = useMutation({
    mutationFn: () => api.reprocess(id),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs", id] }),
  });
  const jobs = useQuery({
    queryKey: ["jobs", id],
    queryFn: () => api.jobs(id),
  });
  const job = useJob(reprocess.data?.id ?? jobs.data?.[0]?.id);
  const pages = useQuery({
    queryKey: ["pages", id, job.data?.status],
    queryFn: () => api.pages(id),
  });
  const document = useQuery({
    queryKey: ["document", id],
    queryFn: () => api.document(id),
  });
  const fields = useQuery({
    queryKey: ["fields", id, job.data?.status],
    queryFn: () => api.fields(id),
  });
  const [selected, setSelected] = useState<{
    id: string;
    evidence: PdfEvidence;
  }>();
  const initial = fields.data?.find((f) => f.id === fieldId);
  const toPdf = (e: import("@/lib/api/types").Evidence): PdfEvidence => ({
    page: e.page_no,
    bbox: e.bbox,
    pageWidth: e.page_width,
    pageHeight: e.page_height,
  });
  const evidence =
    selected?.evidence ??
    citationEvidence(source, pages.data) ??
    (initial?.evidence[0] ? toPdf(initial.evidence[0]) : undefined);
  if (document.isPending) return <Loading />;
  if (document.isError)
    return <ErrorState retry={document.refetch} error={document.error} />;
  return (
    <>
      <div className="analyzer-document-bar">
        <span>{document.data.filename_original}</span>
        <div>
          <Button asChild variant="ghost" size="sm">
            <a href={api.file(document.data)} target="_blank" rel="noreferrer">
              {ru.common.original}
              <ExternalLink size={14} />
            </a>
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={
              reprocess.isPending ||
              (!!job.data &&
                ![
                  "COMPLETED",
                  "PARTIALLY_COMPLETED",
                  "FAILED",
                  "CANCELLED",
                ].includes(job.data.status))
            }
            onClick={() => reprocess.mutate()}
          >
            {ru.analyzer.reprocess}
          </Button>
        </div>
      </div>
      <ApiProblem error={reprocess.error} />
      <div className="analyzer-split">
        <PdfViewer
          fileUrl={api.file(document.data)}
          evidence={evidence}
          sourcePage={source.page}
          pages={pages.data}
        />
        <section className="fields-panel" aria-label={ru.analyzer.fields}>
          <div className="fields-title">
            <h2>{ru.analyzer.fields}</h2>
            <span className="count">
              {fields.data?.length.toLocaleString("ru-RU") ?? "—"}
            </span>
          </div>
          {fields.isPending ? (
            <Loading />
          ) : fields.isError ? (
            <ErrorState retry={fields.refetch} error={fields.error} />
          ) : !fields.data.length ? (
            <Empty title={ru.analyzer.noFields} />
          ) : (
            fields.data.map((field) => (
              <FieldCard
                key={field.id}
                field={field}
                documentId={id}
                active={(selected?.id ?? fieldId) === field.id}
                onSource={() => {
                  if (field.evidence[0])
                    setSelected({
                      id: field.id,
                      evidence: toPdf(field.evidence[0]),
                    });
                }}
              />
            ))
          )}
        </section>
      </div>
    </>
  );
}
export function AnalyzerPage() {
  const params = useSearchParams();
  const router = useRouter();
  const workspace = useWorkspace();
  const [choice, setChoice] = useState("");
  const documents = useQuery({
    queryKey: ["documents", workspace.projectId],
    queryFn: () => api.documents(workspace.projectId),
    enabled: !!workspace.projectId,
  });
  const requested = params.get("document");
  const selected =
    requested ??
    (documents.data?.some((d) => d.id === choice)
      ? choice
      : documents.data?.[0]?.id);
  return (
    <>
      <PageHeading
        title={ru.analyzer.title}
        description={ru.analyzer.subtitle}
        action={
          documents.data?.length ? (
            <label className="inline-label">
              {ru.analyzer.select}
              <select
                value={selected ?? ""}
                onChange={(e) => {
                  setChoice(e.target.value);
                  if (requested)
                    router.push(
                      `/analyzer?document=${encodeURIComponent(e.target.value)}`,
                    );
                }}
              >
                {documents.data.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.filename_original}
                  </option>
                ))}
              </select>
            </label>
          ) : undefined
        }
      />
      {workspace.isError ? (
        <ErrorState retry={workspace.refetch} />
      ) : workspace.isPending ? (
        <Loading />
      ) : !workspace.projectId ? (
        <Empty title={ru.common.noProject} />
      ) : selected ? (
        <AnalyzerDocument
          key={`${selected}-${params.get("page")}-${params.get("bbox")}-${params.get("field")}`}
          id={selected}
          fieldId={params.get("field")}
          source={citationLocation(params)}
        />
      ) : documents.isError ? (
        <ErrorState retry={documents.refetch} error={documents.error} />
      ) : documents.isPending ? (
        <Loading />
      ) : (
        <Empty title={ru.analyzer.noDocuments}>
          <Button asChild variant="outline">
            <Link href={`/projects/${workspace.projectId}`}>
              {ru.projects.upload}
            </Link>
          </Button>
        </Empty>
      )}
    </>
  );
}
