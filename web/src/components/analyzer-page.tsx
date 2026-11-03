"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { api } from "@/lib/api/client";
import type { PdfEvidence } from "@/lib/bbox";
import { ru } from "@/lib/i18n";
import { PdfViewer } from "./pdf-viewer";
import { useWorkspace } from "./providers";
import { FieldCard } from "./field-card";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Button } from "./ui/button";
function AnalyzerDocument({
  id,
  fieldId,
}: {
  id: string;
  fieldId: string | null;
}) {
  const document = useQuery({
    queryKey: ["document", id],
    queryFn: () => api.document(id),
  });
  const fields = useQuery({
    queryKey: ["fields", id],
    queryFn: () => api.fields(id),
  });
  const [selected, setSelected] = useState<{
    id: string;
    evidence: PdfEvidence;
  }>();
  const initial = fields.data?.find((f) => f.id === fieldId);
  const evidence = selected?.evidence ?? initial?.evidence;
  if (document.isPending) return <Loading />;
  if (document.isError) return <ErrorState retry={document.refetch} />;
  return (
    <>
      <div className="analyzer-document-bar">
        <span>{document.data.name}</span>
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
            disabled
            title={ru.analyzer.reprocessNote}
          >
            {ru.analyzer.reprocess}
          </Button>
        </div>
      </div>
      <div className="analyzer-split">
        <PdfViewer fileUrl={api.file(document.data)} evidence={evidence} />
        <section className="fields-panel" aria-label={ru.analyzer.fields}>
          <div className="fields-title">
            <h2>{ru.analyzer.fields}</h2>
            <span className="count">{fields.data?.length ?? "—"}</span>
          </div>
          {fields.isPending ? (
            <Loading />
          ) : fields.isError ? (
            <ErrorState retry={fields.refetch} />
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
                  if (field.evidence)
                    setSelected({
                      id: field.id,
                      evidence: { ...field.evidence },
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
                    {d.name}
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
          key={selected}
          id={selected}
          fieldId={params.get("field")}
        />
      ) : documents.isError ? (
        <ErrorState retry={documents.refetch} />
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
