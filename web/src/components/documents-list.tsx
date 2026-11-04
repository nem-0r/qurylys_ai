"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowUpRight, FileText } from "lucide-react";
import { api } from "@/lib/api/client";
import type { DocumentRecord } from "@/lib/api/types";
import { enumLabel } from "@/lib/enum-label";
import { useProjectDocuments } from "@/lib/project-documents";
import { ProjectStatusSummary } from "./project-status-summary";
import { JobControls, JobProgress } from "./job-progress";
import { JobBadge, StatusPill } from "./ui/badge";
import { Button } from "./ui/button";
import { Empty, ErrorState, Loading } from "./feedback";

function LegacyJobStatus({ documentId }: { documentId: string }) {
  const { t } = useI18n();
  const jobs = useQuery({ queryKey: ["jobs", documentId], queryFn: () => api.jobs(documentId) });
  return jobs.isError ? <span className="error">{t.common.error}</span> : jobs.data?.[0] ? <JobProgress initial={jobs.data[0]} /> :
    <span className="muted">{jobs.isPending ? t.common.loading : t.projects.noJobs}</span>;
}
function IndexStatus({ status }: { status?: string }) {
  const { t } = useI18n();
  const labels = { pending: t.ui.indexPending, indexed: t.ui.indexed, not_indexed: t.ui.notIndexed, failed: t.ui.indexFailed };
  return <div className="document-index" role="group" aria-label={t.ui.indexLabel}><StatusPill
    tone={status === "indexed" ? "success" : status === "failed" ? "danger" : status === "pending" ? "info" : "neutral"}
    live={status === "pending"}
  >{enumLabel(labels, status ?? "", t.ui.indexUnknown)}</StatusPill></div>;
}
function DocumentRow({ document, index, measure, onJob, detailsId, selected }: { document: DocumentRecord; index: number; measure?: (node: HTMLTableRowElement | null) => void; onJob: (id: string, trigger: HTMLButtonElement) => void; detailsId: string; selected: boolean }) {
  const { t } = useI18n();
  const nameId = useId();
  return <tr ref={measure} data-index={index} data-document={document.id} aria-rowindex={index + 2}>
    <td><Link className="project-name" href={`/analyzer?document=${encodeURIComponent(document.id)}`}>
      <span className="file-icon"><FileText size={19} /></span>
      <span><strong id={nameId}>{document.filename_original}</strong><small>{enumLabel({ contract: t.projects.contract, boq: t.projects.boq }, document.doc_type, t.ui.unknownDocType)} · PDF</small></span>
    </Link></td>
    <td>{enumLabel(t.languages, document.language, t.ui.unknownLanguage)}</td>
    <td>
      {document.latest_job === undefined ? <LegacyJobStatus documentId={document.id} /> : document.latest_job ? <JobBadge status={document.latest_job.status} /> : <span className="muted">{t.projects.noJobs}</span>}
      <IndexStatus status={document.index_status} />
    </td>
    <td><div className="document-row-actions">
      {document.latest_job && <Button type="button" variant="ghost" size="sm" onClick={(event) => onJob(document.id, event.currentTarget)} aria-expanded={selected} aria-controls={selected ? detailsId : undefined} aria-describedby={nameId}>{t.ui.jobDetails}</Button>}
      <Link className="table-link" href={`/analyzer?document=${encodeURIComponent(document.id)}`} aria-label={`${t.common.open}: ${document.filename_original}`}><ArrowUpRight size={17} /></Link>
    </div></td>
  </tr>;
}
/** Full job details are fetched only after an explicit action; the table uses the aggregate. */
function JobDetails({ document, close, id }: { document: DocumentRecord; close: () => void; id: string }) {
  const { t } = useI18n();
  const panel = useRef<HTMLElement>(null);
  useEffect(() => { panel.current?.focus(); }, []);
  const latest = document.latest_job!;
  const query = useQuery({ queryKey: ["project-job-details", latest.id, latest.status], queryFn: () => api.job(latest.id) });
  return <section id={id} ref={panel} tabIndex={-1} className="document-job-details" aria-label={`${t.ui.jobDetails}: ${document.filename_original}`}>
    <div className="panel-toolbar"><h3>{document.filename_original}</h3><Button type="button" variant="ghost" size="sm" onClick={close}>{t.common.close}</Button></div>
    {query.isPending ? <Loading /> : query.isError ? <ErrorState error={query.error} retry={query.refetch} /> : <JobControls job={query.data} />}
  </section>;
}
function DocumentsTable({ documents }: { documents: DocumentRecord[] }) {
  const { t, formatLocale } = useI18n();
  const scroll = useRef<HTMLDivElement>(null);
  const [paged, setPaged] = useState(false);
  const [page, setPage] = useState(0);
  const [selectedId, setSelectedId] = useState<string>();
  const detailsId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const large = documents.length > 100;
  const virtual = large && !paged;
  const currentPage = Math.min(page, Math.max(0, Math.ceil(documents.length / 50) - 1));
  // Mutable virtualizer reads must stay outside React Compiler memoization.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({ count: documents.length, getScrollElement: () => scroll.current, estimateSize: () => 104, overscan: 5,
    getItemKey: (index) => documents[index].id, enabled: virtual, initialRect: { width: 1000, height: 560 } });
  const rows = virtualizer.getVirtualItems();
  const start = large && paged ? currentPage * 50 : 0;
  const visible = virtual ? rows.map((row) => ({ index: row.index, document: documents[row.index] })) : documents.slice(start, large && paged ? start + 50 : undefined).map((document, i) => ({ index: start + i, document }));
  const selected = documents.find((document) => document.id === selectedId && document.latest_job);
  return <>
    {large && <div className="documents-navigation">
      <Button type="button" variant="outline" size="sm" aria-pressed={paged} onClick={() => setPaged((value) => !value)}>{paged ? t.ui.scrollMode : t.ui.pageMode}</Button>
      {paged && <>
        <Button type="button" variant="outline" size="sm" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>{t.ui.previousPage}</Button>
        <span role="status" className="small">{t.ui.documentsRange}: {(start + 1).toLocaleString(formatLocale)}–{Math.min(start + 50, documents.length).toLocaleString(formatLocale)} / {documents.length.toLocaleString(formatLocale)}</span>
        <Button type="button" variant="outline" size="sm" disabled={start + 50 >= documents.length} onClick={() => setPage(currentPage + 1)}>{t.ui.nextPage}</Button>
      </>}
    </div>}
    <div ref={scroll} className={`table-scroll${virtual ? " documents-virtual-scroll" : ""}`} tabIndex={virtual ? 0 : undefined} role={virtual ? "region" : undefined} aria-label={virtual ? t.common.documents : undefined}>
      <table aria-label={t.common.documents} aria-rowcount={documents.length + 1}>
        <thead><tr aria-rowindex={1}><th scope="col">{t.common.name}</th><th scope="col">{t.common.language}</th><th scope="col">{t.common.status}</th><th scope="col"><span className="sr-only">{t.common.actions}</span></th></tr></thead>
        <tbody>
          {virtual && rows[0]?.start > 0 && <tr aria-hidden="true" className="document-spacer"><td colSpan={4} style={{ height: rows[0].start }} /></tr>}
          {visible.map(({ document, index }) => <DocumentRow key={document.id} document={document} index={index} measure={virtual ? virtualizer.measureElement : undefined} detailsId={detailsId} selected={document.id === selectedId} onJob={(id, button) => { trigger.current = button; setSelectedId(id); }} />)}
          {virtual && rows.length > 0 && <tr aria-hidden="true" className="document-spacer"><td colSpan={4} style={{ height: Math.max(0, virtualizer.getTotalSize() - rows[rows.length - 1].end) }} /></tr>}
        </tbody>
      </table>
    </div>
    {selected && <JobDetails key={selected.latest_job!.id} id={detailsId} document={selected} close={() => { setSelectedId(undefined); if (trigger.current?.isConnected) trigger.current.focus(); else scroll.current?.focus(); }} />}
  </>;
}
export function DocumentsList({ projectId }: { projectId: string }) {
  const { t, formatLocale } = useI18n();
  const query = useProjectDocuments(projectId);
  // Preserve stale rows and summary during transient poll errors; expose retry separately.
  return <div className="panel">
    <div className="panel-toolbar"><h2>{t.common.documents}</h2><span className="count">{query.data?.length.toLocaleString(formatLocale) ?? "—"}</span></div>
    {query.isError && <ErrorState retry={query.refetch} error={query.error} />}
    {query.data && <ProjectStatusSummary documents={query.data} />}
    {query.isPending ? <Loading /> : !query.data ? null : !query.data.length ? <Empty title={t.projects.documentsEmpty} /> : <DocumentsTable key={projectId} documents={query.data} />}
  </div>;
}
