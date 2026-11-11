"use client";
import { formatNumber } from "@/lib/number-format";
import Link from "next/link";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { packagesApi, type Checklist, type ChecklistInput, type PackageDecision, type PackageDocument, type PackageKind, type PackageRequirement, type PackageRun } from "@/lib/api/packages";
import { ApiError, USE_MOCKS } from "@/lib/api/client";
import { packageCopy } from "@/lib/packages-copy";
import { enumLabel } from "@/lib/enum-label";
import { useAccessRefusal } from "./use-access-refusal";
import { useWorkspace } from "./providers";
import { DisplayDate } from "./display-date";
import { formatDisplayDateTime } from "@/lib/date-time";
import { useI18n } from "./i18n-provider";
import { ApiProblem } from "./api-problem";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Button } from "./ui/button";
import { Badge } from "./ui/badge";
const kinds = ["contract", "boq", "drawing", "specification"] as const;

function ChecklistForm({ projectId, previous, done }: { projectId: string; previous?: Checklist; done: (id: string) => void }) {
  const { locale } = useI18n(); const c = packageCopy(locale);
  const lock = useRef(false);
  const [empty, setEmpty] = useState(false);
  const mutation = useMutation({ mutationFn: (body: ChecklistInput) => packagesApi.createTemplate(projectId, body, previous?.id), retry: false, onSuccess: (row) => done(row.id), onSettled: () => { lock.current = false; } });
  return <form className="panel form-stack" aria-label={c.user} onSubmit={(event) => {
    event.preventDefault(); if (lock.current) return;
    const data = new FormData(event.currentTarget);
    const items = kinds.filter((kind) => data.has(`use-${kind}`)).map((kind) => ({ kind, label: c.kinds[kind], min_count: Number(data.get(`count-${kind}`)) }));
    if (!items.length) { setEmpty(true); return; }
    setEmpty(false);
    lock.current = true;
    mutation.mutate({ name: String(data.get("name")), source: String(data.get("source")).trim() || null, items });
  }}>
    <h2>{previous ? `${c.version} · ${previous.name} v${previous.version}` : c.create}</h2>
    <label>{c.name}<input name="name" required maxLength={120} defaultValue={previous?.name ?? ""} readOnly={!!previous} /></label>
    <label>{c.source}<input name="source" maxLength={500} defaultValue={previous?.source ?? ""} /></label>
    <fieldset disabled={mutation.isPending}><legend>{c.required}</legend>{kinds.map((kind) => <div key={kind} className="form-row">
      <label><input type="checkbox" name={`use-${kind}`} defaultChecked={previous ? previous.items.some((item) => item.kind === kind) : kind === "contract"} />{c.kinds[kind]}</label>
      <label>{c.required} · {c.kinds[kind]}<input type="number" name={`count-${kind}`} min={1} max={20} defaultValue={previous?.items.find((item) => item.kind === kind)?.min_count ?? 1} /></label>
    </div>)}</fieldset>
    {empty && <p role="alert" className="error">{c.chooseKind}</p>}<ApiProblem error={mutation.error} /><Button type="submit" disabled={mutation.isPending}>{previous ? c.version : c.create}</Button>
  </form>;
}

function RowReview({ row, busy, reclassify, submit }: { row: PackageDocument | PackageRequirement; busy: boolean; reclassify: boolean; submit: (body: { action: PackageDecision["action"]; expected_seq: number; classification?: PackageKind; comment?: string }) => Promise<void> | void }) {
  const { locale } = useI18n(); const c = packageCopy(locale); const [action, setAction] = useState<PackageDecision["action"]>("confirm");
  const [draft, setDraft] = useState<{ seq: number; context: string } | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const seq = row.review_seq ?? 0;
  // Reclassifying a document can change requirement counts without appending a
  // requirement decision. Fence the displayed facts as well as the row sequence.
  const context = JSON.stringify([seq, row.status,
    "classification" in row ? row.classification : [row.found_count, row.min_count]]);
  const changed = draft !== null && draft.context !== context;
  const capture = () => setDraft((previous) => previous ?? { seq, context });
  function resetDraft() {
    form.current?.reset();
    setAction("confirm");
    setDraft(null);
  }
  return <details onToggle={(event) => { if (event.currentTarget.open) capture(); }}><summary>{c.history} ({formatNumber(row.history?.length ?? 0)})</summary>
    <ol>{row.history?.map((item) => <li key={item.seq}>{item.seq} · {({ confirm: c.confirmed, reclassify: c.reclassified, dismiss: c.dismissed })[item.action]}{item.classification ? ` · ${enumLabel(c.kinds, item.classification, c.unknown)}` : ""} · {item.actor}<p>{item.comment}</p><DisplayDate value={item.created_at} /></li>)}</ol>
    {changed && <p role="alert">{c.decisionChanged}</p>}
    <form ref={form} className="form-stack" onInput={capture} onChange={capture} onSubmit={async (event) => {
      event.preventDefault();
      if (busy || changed) return;
      const data = new FormData(event.currentTarget);
      capture();
      try {
        await submit({ action, expected_seq: draft?.seq ?? seq, ...(action === "reclassify" ? { classification: data.get("classification") as PackageKind } : {}), comment: String(data.get("comment")).trim() || undefined });
        resetDraft();
      } catch { /* RunPanel keeps the rejection visible; retain the draft. */ }
    }}>
      <label>{c.save}<select name="decision" value={action} disabled={busy} onChange={(e) => setAction(e.target.value as PackageDecision["action"])}><option value="confirm">{c.confirm}</option>{reclassify && <option value="reclassify">{c.reclassify}</option>}<option value="dismiss">{c.dismiss}</option></select></label>
      {action === "reclassify" && <label>{c.reclassify}<select name="classification" disabled={busy}>{[...kinds, "unknown" as const].map((kind) => <option key={kind} value={kind}>{c.kinds[kind]}</option>)}</select></label>}
      <label>{c.comment}<textarea name="comment" maxLength={2000} rows={2} disabled={busy} /></label>
      <Button type="submit" disabled={busy || changed}>{c.save}</Button>
      {changed && <Button type="button" variant="outline" disabled={busy} onClick={resetDraft}>{c.newDecision}</Button>}
    </form>
  </details>;
}

export function PackageReportView({ run, busy = false, decide }: { run: PackageRun; busy?: boolean; decide?: (row: string, body: Parameters<typeof packagesApi.decide>[3]) => Promise<void> | void }) {
  const { locale } = useI18n(); const c = packageCopy(locale);
  const states = { completed: c.completed, partial: c.partial, failed: c.failed, present: c.present, missing: c.missing, classified: c.classified, unclassified: c.unclassified, not_checked: c.not_checked };
  const report = run.current;
  const decision = (action: string | null | undefined) => action ? enumLabel({ confirm: c.confirmed, reclassify: c.reclassified, dismiss: c.dismissed }, action, c.unknown) : c.proposed;
  return <section className="panel form-stack">
    <h2>{enumLabel(states, run.status, c.unknown)}</h2>
    <p>{c.stale}</p><p className="small muted">{run.classifier_version} · <DisplayDate value={run.created_at} /></p><p>{c.scope}</p>
    <p>{report.template ? `${c.user}: ${report.template.name} v${report.template.version}` : c.none}</p>
    {report.template && <section><h3>{c.requirements}</h3>{report.requirements.map((row) => <article key={row.row_id} className="finding"><h4>{row.label}</h4><Badge>{decision(row.decision_action)}</Badge><Badge tone={row.status === "present" ? "success" : "warning"}>{enumLabel(states, row.status, c.unknown)}</Badge><p>{c.required}: {formatNumber(row.min_count)} · {c.found}: {formatNumber(row.found_count)}</p>{decide && <RowReview key={row.row_id} row={row} busy={busy} reclassify={false} submit={(body) => decide(row.row_id, body)} />}</article>)}</section>}
    <h3>{c.documents}</h3>{!report.documents.length && <Empty title={c.empty} />}
    {report.documents.map((row) => <article key={row.row_id} className="finding" style={{ overflowWrap: "anywhere" }}>
      <h4>{row.filename}</h4><Badge>{decision(row.decision_action)}</Badge><p>{enumLabel(c.kinds, row.classification, c.unknown)} · <Badge tone={row.status === "classified" ? "info" : "warning"}>{enumLabel(states, row.status, c.unknown)}</Badge></p>
      <p>{enumLabel(c.reasons, row.reason, c.unknown)}</p>
      {row.evidence.map((evidence, index) => evidence.source === "declared_type" ? <p key={index} className="small muted">{c.metadata}: {enumLabel(c.kinds, evidence.value ?? "", c.unknown)}</p> : <div key={index}><Link className="text-link" href={`/analyzer?${new URLSearchParams({ document: row.document_id, page: String(evidence.page_no), ...(evidence.bbox ? { bbox: evidence.bbox.join(","), pw: String(evidence.page_width), ph: String(evidence.page_height) } : {}) })}`}>{c.page} {evidence.page_no}</Link><blockquote>{evidence.text}</blockquote></div>)}
      {decide && <RowReview key={row.row_id} row={row} busy={busy} reclassify={row.status !== "not_checked"} submit={(body) => decide(row.row_id, body)} />}
    </article>)}
    <details><summary>{c.original}</summary><pre className="research-json">{JSON.stringify(run.snapshot, null, 2)}</pre></details>
  </section>;
}

function RunPanel({ projectId, runId }: { projectId: string; runId: string }) {
  const { locale } = useI18n(); const c = packageCopy(locale);
  const client = useQueryClient(); const key = ["package-run", projectId, runId];
  const query = useQuery({ queryKey: key, queryFn: () => packagesApi.run(projectId, runId) });
  const accessRefusal = useAccessRefusal(key, query.error);
  const lock = useRef(false);
  const mutation = useMutation({ mutationFn: ({ row, body }: { row: string; body: Parameters<typeof packagesApi.decide>[3] }) => packagesApi.decide(projectId, runId, row, body), retry: false, onSuccess: (value) => client.setQueryData(key, value), onError: () => client.invalidateQueries({ queryKey: key }).then(() => {}).catch(() => {}), onSettled: () => { lock.current = false; } });
  if (accessRefusal) return <ErrorState error={accessRefusal} retry={query.refetch} />;
  if (query.isPending) return <Loading />;
  if (!query.data) return <ErrorState error={query.error} retry={query.refetch} />;
  const uncertain = mutation.isError && (!(mutation.error instanceof ApiError) || mutation.error.status >= 500);
  // Failed reconciliation must preserve mounted row drafts and block sending
  // against the stale snapshot until an authoritative GET succeeds.
  return <><ApiProblem error={mutation.error} />
    {uncertain && <p role="status">{c.decisionUncertain}</p>}
    {query.isError && <ErrorState error={query.error} retry={query.refetch} />}
    <PackageReportView run={query.data} busy={mutation.isPending || query.isFetching || query.isError} decide={async (row, body) => { if (lock.current || query.isFetching || query.isError) throw new Error("Package decision busy"); lock.current = true; await mutation.mutateAsync({ row, body }); }} /></>;
}

function ProjectPackages({ projectId }: { projectId: string }) {
  const { locale } = useI18n(); const c = packageCopy(locale); const client = useQueryClient();
  const [selected, setSelected] = useState(""); const [runId, setRunId] = useState(""); const [editVersion, setEditVersion] = useState(false);
  const templates = useQuery({ queryKey: ["package-templates", projectId], queryFn: () => packagesApi.templates(projectId), enabled: !USE_MOCKS });
  const runs = useQuery({ queryKey: ["package-runs", projectId], queryFn: () => packagesApi.runs(projectId), enabled: !USE_MOCKS });
  const lock = useRef(false);
  const create = useMutation({ mutationFn: (templateId: string | null) => packagesApi.start(projectId, templateId), retry: false, onSuccess: async (row) => { client.setQueryData(["package-run", projectId, row.id], row); setRunId(row.id); await client.invalidateQueries({ queryKey: ["package-runs", projectId] }).catch(() => {}); }, onSettled: () => { lock.current = false; } });
  if (USE_MOCKS) return <p className="dataset-note">{c.mock}</p>;
  if (templates.isPending || runs.isPending) return <Loading />;
  if (templates.isError || runs.isError) return <ErrorState error={templates.error || runs.error} retry={() => { void templates.refetch(); void runs.refetch(); }} />;
  const previous = templates.data.find((row) => row.id === selected);
  return <>
    <div className="panel form-stack"><label>{c.choose}<select name="package-template" value={selected} onChange={(e) => { setSelected(e.target.value); setEditVersion(false); }}><option value="">{c.none}</option>{templates.data.map((row) => <option key={row.id} value={row.id}>{row.name} v{row.version}</option>)}</select></label>
      <Button disabled={create.isPending} onClick={() => { if (lock.current) return; lock.current = true; create.mutate(selected || null); }}>{create.isPending ? c.running : c.start}</Button>
      {previous && <Button variant="outline" onClick={() => setEditVersion(!editVersion)}>{c.version}</Button>}
      {create.error instanceof ApiError && create.error.problem.type?.endsWith("/package-limit") ? <p role="alert" className="error">{c.limit}</p> : <ApiProblem error={create.error} />}
    </div>
    <details open={editVersion}><summary>{editVersion ? c.version : c.create}</summary><ChecklistForm key={editVersion ? selected : "new"} projectId={projectId} previous={editVersion ? previous : undefined} done={(id) => { void client.invalidateQueries({ queryKey: ["package-templates", projectId] }); setSelected(id); setEditVersion(false); }} /></details>
    <div className="panel form-stack"><label>{c.history}<select name="package-run" value={runId} onChange={(e) => setRunId(e.target.value)}><option value="">{c.noRuns}</option>{runs.data.map((row) => <option key={row.id} value={row.id} title={row.created_at}>{formatDisplayDateTime(row.created_at, locale)} · {enumLabel({ completed: c.completed, partial: c.partial, failed: c.failed }, row.status, c.unknown)}</option>)}</select></label></div>
    {runId && <RunPanel key={runId} projectId={projectId} runId={runId} />}
  </>;
}
export function PackagesPage() {
  const { locale, t } = useI18n(); const c = packageCopy(locale); const workspace = useWorkspace();
  return <><PageHeading title={c.title} description={c.description} />{workspace.isPending ? <Loading /> : workspace.isError ? <ErrorState retry={workspace.refetch} /> : workspace.projectId ? <ProjectPackages key={workspace.projectId} projectId={workspace.projectId} /> : <Empty title={t.projects.empty} />}</>;
}
