"use client";
import { formatNumber } from "@/lib/number-format";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { useJob } from "@/lib/api/polling";
import { ApiProblem } from "./api-problem";
import { JobControls } from "./job-progress";
import { api, ApiError } from "@/lib/api/client";
import { locatedFieldEvidence } from "@/lib/evidence";
import { cacheJob, isActiveJob } from "@/lib/jobs";
import type { PdfEvidence } from "@/lib/bbox";
import {
  citationEvidence,
  citationLocation,
  type CitationLocation,
} from "@/lib/chat";
import { PdfViewer } from "./pdf-viewer";
import { ComponentBoundary } from "./component-boundary";
import { useDocumentSource } from "./use-document-source";
import { useWorkspace } from "./providers";
import { FieldCard } from "./field-card";
import { BoqLines } from "./boq-lines";
import { boqSources } from "@/lib/boq";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Button } from "./ui/button";
import { useAccessRefusal } from "./use-access-refusal";
// Definitive client/auth/not-found responses invalidate access to the cached view.
// A transport/server outage can retain cached document metadata and local drafts.
function blockingDocumentError(error: Error | null): boolean {
  return error instanceof ApiError && error.status < 500;
}

export function AnalyzerDocument({
  id,
  fieldId,
  lineId,
  source,
}: {
  id: string;
  fieldId: string | null;
  lineId?: string | null;
  source: CitationLocation;
}) {
  const { t, locale } = useI18n();
  const resultsPanel = useRef<HTMLElement>(null);
  const client = useQueryClient();
  const reprocess = useMutation({
    mutationFn: (withLlm: boolean) => api.reprocess(id, withLlm ? ["rule", "llm"] : ["rule"]),
    onSuccess: (job) => cacheJob(client, job, true),
    onSettled: () => client.invalidateQueries({ queryKey: ["jobs", id] }),
    retry: false,
  });
  const jobs = useQuery({
    queryKey: ["jobs", id],
    queryFn: () => api.jobs(id),
  });
  const job = useJob(jobs.data?.[0]?.id);
  const pages = useQuery({
    queryKey: ["pages", id, job.data?.id, job.data?.status],
    queryFn: () => api.pages(id),
  });
  const document = useQuery({
    queryKey: ["document", id],
    queryFn: () => api.document(id),
  });
  const fields = useQuery({
    queryKey: ["fields", id, job.data?.id, job.data?.status],
    queryFn: () => api.fields(id),
  });
  const boq = useQuery({
    queryKey: ["boq-lines", id, job.data?.id, job.data?.status],
    queryFn: () => api.boqLines(id),
  });
  // Any document-scoped endpoint can observe revoked access or removal before
  // metadata refreshes. Do not keep rendering cached results/PDF after that reply.
  // A missing individual job is different: it does not mean the document is gone.
  const documentRefusal = useAccessRefusal(["document", id], document.error);
  const fieldsRefusal = useAccessRefusal(["fields", id, job.data?.id, job.data?.status], fields.error);
  const boqRefusal = useAccessRefusal(["boq-lines", id, job.data?.id, job.data?.status], boq.error);
  const pagesRefusal = useAccessRefusal(["pages", id, job.data?.id, job.data?.status], pages.error);
  const jobsRefusal = useAccessRefusal(["jobs", id], jobs.error);
  const jobRefusal = useAccessRefusal(["job", jobs.data?.[0]?.id], job.error, false);
  const denied = [
    { query: document, error: documentRefusal }, { query: fields, error: fieldsRefusal },
    { query: boq, error: boqRefusal }, { query: pages, error: pagesRefusal },
    { query: jobs, error: jobsRefusal }, { query: job, error: jobRefusal },
  ].find((entry) => entry.error);
  const original = useDocumentSource(denied ? undefined : document.data);
  const snapshot = `${job.data?.id}:${job.data?.status}:${boq.data?.extraction_run_id}`;
  const [selected, setSelected] = useState<{
    id: string;
    evidence?: PdfEvidence;
    page: number;
    snapshot: string;
    revision: number;
  }>();
  const currentSelection = selected?.snapshot === snapshot ? selected : undefined;
  const initial = fields.data?.find((f) => f.id === fieldId);
  const toPdf = (e: import("@/lib/api/types").Evidence): PdfEvidence => ({
    page: e.page_no,
    bbox: e.bbox,
    pageWidth: e.page_width,
    pageHeight: e.page_height,
  });
  const linkedLine = boq.data?.lines.find((line) => line.id === lineId);
  const linkedSource = linkedLine ? boqSources(linkedLine, pages.data, t)[0] : undefined;
  const initialEvidence = initial && locatedFieldEvidence(initial);
  // A page-only citation is an intentional source, including while dimensions
  // load or its bbox is invalid. Never substitute geometry from another source:
  // PdfViewer gives evidence.page priority over sourcePage.
  const evidence = currentSelection ? currentSelection.evidence :
    source.page !== undefined ? citationEvidence(source, pages.data) :
    linkedSource?.evidence ?? (initialEvidence ? toPdf(initialEvidence) : undefined);
  if (denied) return <ErrorState retry={denied.query.refetch} error={denied.query.error ?? denied.error} />;
  if (document.isPending) return <Loading />;
  if (document.isError && (!document.data || blockingDocumentError(document.error)))
    return <ErrorState retry={document.refetch} error={document.error} />;
  const showBoq = document.data.doc_type === "boq" || !!boq.data?.lines.length;
  return (
    <>
      <div className="analyzer-document-bar">
        <span>{document.data.filename_original}</span>
        <div>
          {original.source?.url ? (
            <Button asChild variant="ghost" size="sm">
              <a href={original.source.url} target="_blank" rel="noreferrer">
                {t.common.original}
                <ExternalLink size={14} />
              </a>
            </Button>
          ) : (
            <Button variant="ghost" size="sm" disabled>{t.common.original}</Button>
          )}
          <Button
            variant="outline"
            size="sm"
            disabled={
              reprocess.isPending ||
              !jobs.isSuccess ||
              (!!jobs.data?.length && !job.data) ||
              (!!job.data && isActiveJob(job.data.status)) ||
              job.isError
            }
            onClick={() => reprocess.mutate(false)}
          >
            {t.analyzer.reprocess}
          </Button>
          <Button variant="outline" size="sm" disabled={reprocess.isPending || !jobs.isSuccess || (!!jobs.data?.length && !job.data) || (!!job.data && isActiveJob(job.data.status)) || job.isError} onClick={() => reprocess.mutate(true)}>
            {locale === "kk" ? "LLM арқылы қайта өңдеу" : "Повторная обработка с LLM"}
          </Button>
        </div>
      </div>
      {document.isError && <>
        <p role="status">{t.analyzer.documentRefreshUncertain}</p>
        <ErrorState error={document.error} retry={() => {
          resultsPanel.current?.focus();
          return document.refetch();
        }} />
      </>}
      {jobs.isError && <ErrorState retry={jobs.refetch} error={jobs.error} />}
      {jobs.isPending && <Loading />}
      {job.data ? <JobControls key={job.data.id} job={job.data} pollError={job.error} retry={job.refetch} showAnalyzerLink={false} /> :
        job.isError ? <ErrorState retry={job.refetch} error={job.error} /> :
        !!jobs.data?.length && <Loading />}
      <ApiProblem error={reprocess.error} />
      {lineId && boq.isSuccess && !linkedLine && <p className="notice" role="status">{t.analyzer.linkedLineMissing}</p>}
      {fieldId && fields.isSuccess && !initial && <p className="notice" role="status">{t.analyzer.linkedFieldMissing}</p>}
      {job.data?.status === "CANCELLED" && (!!fields.data?.length || !!boq.data?.lines.length) && <p className="notice" role="status">
        {locale === "kk" ? "Қайта өңдеу тоқтатылды. Төменде алдыңғы өңдеудің сақталған нәтижелері көрсетілген." : "Повторная обработка отменена. Ниже показаны сохранённые результаты предыдущей обработки."}
      </p>}
      {pages.isError && <div>
        <p className="notice">{t.analyzer.pagesError}</p>
        <ErrorState retry={pages.refetch} error={pages.error} />
      </div>}
      <div className="analyzer-split">
        {original.source?.error ? (
          <ErrorState error={original.source.error} retry={original.retry} />
        ) : original.source?.url ? (
          <ComponentBoundary key={original.source.url}><PdfViewer
            fileUrl={original.source.url}
            evidence={evidence}
            sourcePage={currentSelection?.page ?? source.page ?? linkedSource?.page}
            selectionKey={currentSelection?.revision}
            pages={pages.data}
          /></ComponentBoundary>
        ) : <Loading />}
        <section ref={resultsPanel} tabIndex={-1} className="fields-panel" aria-label={showBoq ? t.boq.title : t.analyzer.fields}>
          {showBoq && <>
            <div className="fields-title"><h2>{t.boq.title}</h2><span className="count">{formatNumber(boq.data?.lines.length)}</span></div>
            {boq.isError && <>
              {boq.data && <p role="status">{t.analyzer.boqRefreshUncertain}</p>}
              <ErrorState retry={() => {
                // Retry disappears on success; keep focus in the retained results.
                resultsPanel.current?.focus();
                return boq.refetch();
              }} error={boq.error} />
            </>}
            {boq.isPending ? <Loading /> : boq.data && (boq.data.lines.length > 0 || !boq.isError) ?
              <BoqLines data={boq.data} pages={pages.data} activeId={currentSelection?.id ?? linkedLine?.id} onSource={(lineId, location) => setSelected((previous) => ({ id: lineId, evidence: location.evidence, page: location.page, snapshot, revision: (previous?.revision ?? 0) + 1 }))} /> : null}
          </>}
          {!showBoq && boq.isError && <ErrorState retry={boq.refetch} error={boq.error} />}
          {(!showBoq || fields.isError || !!fields.data?.length) && <>
          <div className="fields-title">
            <h2>{t.analyzer.fields}</h2>
            <span className="count">
              {formatNumber(fields.data?.length)}
            </span>
          </div>
          {fields.isError && <>
            {!!fields.data?.length && <p role="status">{t.analyzer.fieldsRefreshUncertain}</p>}
            <ErrorState retry={fields.refetch} error={fields.error} />
          </>}
          {fields.isPending ? (
            <Loading />
          ) : !fields.data ? null : !fields.data.length ? (
            !fields.isError && <Empty title={t.analyzer.noFields} />
          ) : (
            fields.data.map((field) => (
              <FieldCard
                key={field.id}
                reviewBlocked={fields.isError || fields.isFetching}
                retryFields={fields.isError && !fields.isFetching ? () => { void fields.refetch(); } : undefined}
                field={field}
                documentId={id}
                projectId={document.data.project_id}
                active={(currentSelection?.id ?? fieldId) === field.id}
                onSource={() => {
                  const location = locatedFieldEvidence(field);
                  if (location)
                    setSelected((previous) => ({
                      id: field.id,
                      evidence: toPdf(location),
                      page: location.page_no,
                      snapshot,
                      revision: (previous?.revision ?? 0) + 1,
                    }));
                }}
              />
            ))
          )}
          </>}
        </section>
      </div>
    </>
  );
}
export function AnalyzerPage() {
  const { t } = useI18n();
  const params = useSearchParams();
  const router = useRouter();
  const workspace = useWorkspace();
  const [choice, setChoice] = useState("");
  const requested = params.get("document") || null;
  // Resolve deep links before choosing a project. The active workspace may still
  // be the default project after reload or a different project from a prior page.
  const requestedDocument = useQuery({
    queryKey: ["document", requested],
    queryFn: () => api.document(requested!),
    enabled: !!requested,
  });
  const requestedRefusal = useAccessRefusal(["document", requested], requestedDocument.error);
  const target = requested && !requestedRefusal && !blockingDocumentError(requestedDocument.error) ? requestedDocument.data : undefined;
  const projectId = requested ? target?.project_id : workspace.projectId;
  const setProjectId = workspace.setProjectId;
  const requestedProjectId = target?.project_id;
  useEffect(() => {
    if (requestedProjectId) setProjectId(requestedProjectId);
    // Bind only to the resolved link. Including the active workspace would undo
    // a manual project switch while its router navigation is still pending.
  }, [requestedProjectId, setProjectId]);
  const documents = useQuery({
    queryKey: ["documents", projectId],
    queryFn: () => api.documents(projectId!),
    enabled: !!projectId,
  });
  // A just-uploaded document can predate the cached project listing. Its detail
  // response remains authoritative and must have a matching select option.
  const listedDocuments = documents.data ?? [];
  const options = target && !listedDocuments.some((d) => d.id === target.id)
    ? [target, ...listedDocuments]
    : listedDocuments;
  const selected =
    requested ??
    (documents.data?.some((d) => d.id === choice)
      ? choice
      : documents.data?.[0]?.id);
  return (
    <>
      <PageHeading
        title={t.analyzer.title}
        description={t.analyzer.subtitle}
        action={
          options.length ? (
            <label className="inline-label">
              {t.analyzer.select}
              <select
                name="active-document"
                value={selected ?? ""}
                onChange={(e) => {
                  setChoice(e.target.value);
                  if (requested)
                    router.push(
                      `/analyzer?document=${encodeURIComponent(e.target.value)}`,
                    );
                }}
              >
                {options.map((d) => (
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
      ) : requested && requestedDocument.isError && !target ? (
        <ErrorState retry={requestedDocument.refetch} error={requestedDocument.error} />
      ) : requested && requestedDocument.isPending ? (
        <Loading />
      ) : !projectId ? (
        <Empty title={t.common.noProject} />
      ) : selected ? (
        <>
          {documents.isError && <ErrorState retry={documents.refetch} error={documents.error} />}
          <AnalyzerDocument
            key={`${selected}-${params.get("page")}-${params.get("bbox")}-${params.get("field")}-${params.get("line")}`}
            id={selected}
            fieldId={params.get("field")}
            lineId={params.get("line")}
            source={citationLocation(params)}
          />
        </>
      ) : documents.isError ? (
        <ErrorState retry={documents.refetch} error={documents.error} />
      ) : documents.isPending ? (
        <Loading />
      ) : (
        <Empty title={t.analyzer.noDocuments}>
          <Button asChild variant="outline">
            <Link href={`/projects/${projectId}`}>
              {t.projects.upload}
            </Link>
          </Button>
        </Empty>
      )}
    </>
  );
}
