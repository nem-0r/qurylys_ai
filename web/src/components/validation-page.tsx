"use client";
import { DisplayDate } from "./display-date";
import { useI18n } from "./i18n-provider";
import { enumLabel } from "@/lib/enum-label";
import Link from "next/link";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { api, ApiError, USE_MOCKS } from "@/lib/api/client";
import { FINDING_CATEGORIES, type FindingCategory, type FindingsPage } from "@/lib/api/types";
import { useWorkspace } from "./providers";
import { ApiProblem } from "./api-problem";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { FindingCard } from "./finding-card";
import { FINDING_TONES, statusTone, VALIDATION_RUN_TONES } from "@/lib/status";
import { Badge } from "./ui/badge";
import { StatusSummary } from "./ui/status-summary";
import { Button } from "./ui/button";
import { validationActionKey } from "@/lib/validation";

export function ValidationResults({ data, findingId }: { data: FindingsPage; findingId?: string }) {
  const { t, formatLocale, locale } = useI18n();
  if (!data.run) return <Empty title={t.validation.notRun} />;
  const run = data.run;
  const items = findingId ? data.items.filter((finding) => finding.id === findingId) : data.items;
  const categories = [...FINDING_CATEGORIES, ...new Set(items.map((f) => f.category).filter((c) => !FINDING_CATEGORIES.includes(c as FindingCategory)))].filter((category) => !findingId || items.some((finding) => finding.category === category));
  return <>
    <section className="panel validation-run" aria-label={t.validation.run}>
      <h2>{t.validation.run}: <Badge tone={statusTone(VALIDATION_RUN_TONES, run.status)} live={run.status === "running"}>{enumLabel(t.validation.runStatuses, run.status, t.ui.unknownStatus)}</Badge></h2>
      <dl>
        <div><dt>ID</dt><dd><code>{run.id}</code></dd></div>
        <div><dt>{t.validation.runRules}</dt><dd>{run.rules_version}</dd></div>
        {run.finished_at && <div><dt>{t.validation.runTime}</dt><dd><DisplayDate value={run.finished_at} /></dd></div>}
        <div><dt>{t.validation.runCount}</dt><dd>{data.counts.total.toLocaleString(formatLocale)}</dd></div>
      </dl>
      {run.status !== "completed" && <div className="error" role="alert"><p>{t.validation.incomplete}</p></div>}
      {run.status === "completed" && !data.items.length && <p>{t.validation.noFindings}</p>}
      <p className="small muted">{t.validation.snapshot}</p>
    </section>
    <StatusSummary label={t.ui.findingStatuses} items={Object.entries(data.counts.by_status).map(([status, count]) => ({ key: status, label: enumLabel(t.validation.statuses, status, t.ui.unknownStatus), count, tone: statusTone(FINDING_TONES, status) }))} />
    <div className="findings-groups">
      {findingId && <p role="status">{items.length ? (locale === "kk" ? "Таңдалған ескерту" : "Выбранное замечание") : (locale === "kk" ? "Бұл тексеруде ескерту табылмады." : "Замечание не найдено в текущей проверке.")} <Link className="text-link" href={`/validation?${new URLSearchParams({ project: run.project_id })}`}>{t.validation.title}</Link></p>}
      {categories.map((category) => {
        const findings = items.filter((f) => f.category === category);
        return <section key={category} className="panel">
          <div className="panel-toolbar"><h2>{enumLabel(t.validation.categories, category, t.ui.unknownCategory)}</h2><span className="count">{findings.length.toLocaleString(formatLocale)}</span></div>
          {!findings.length ? <div className="quiet-empty">{t.validation.empty}</div> : findings.map((finding) => <FindingCard key={finding.id} finding={finding} />)}
        </section>;
      })}
    </div>
  </>;
}

function ValidationProject({ projectId, findingId }: { projectId: string; findingId?: string }) {
  const { t } = useI18n();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["findings", projectId], queryFn: () => api.findings(projectId) });
  const mutationKey = [...validationActionKey(projectId), "run"];
  const busy = useIsMutating({ mutationKey: validationActionKey(projectId) }) > 0;
  const running = useIsMutating({ mutationKey, exact: true }) > 0;
  const mutation = useMutation({
    mutationKey,
    mutationFn: () => api.validate(projectId),
    retry: false,
    // A lost POST response can still mean the run committed. Never replay it;
    // read authoritative findings on both success and failure, even after navigation.
    onSettled: async () => {
      await client.invalidateQueries({ queryKey: ["findings", projectId] }).catch(() => {});
    },
  });
  return <>
    <div className="validation-actions">
      <Button disabled={busy || query.isFetching} onClick={() => {
        // MutationCache updates synchronously; React's pending render may follow later.
        if (!client.isMutating({ mutationKey: validationActionKey(projectId) }) && !query.isFetching) mutation.mutate();
      }}>{running ? t.validation.starting : t.validation.start}</Button>
      <Button variant="outline" disabled={busy || query.isFetching} onClick={() => query.refetch()}>{t.validation.refresh}</Button>
      <Button asChild variant="outline"><Link href={`/reviews?project=${encodeURIComponent(projectId)}`}>{t.reviewSession.title}</Link></Button>
    </div>
    {USE_MOCKS && <p className="dataset-note">{t.validation.mockNote}</p>}
    <ApiProblem error={mutation.error} />
    {mutation.error && (!(mutation.error instanceof ApiError) || mutation.error.status >= 500) && <p role="status" className="small muted">{t.validation.runUncertain}</p>}
    {query.isPending ? <Loading /> : query.isError ? <ErrorState retry={query.refetch} error={query.error} /> : <ValidationResults data={query.data} findingId={findingId} />}
  </>;
}

export function ValidationPage({ projectId: requestedProjectId, findingId }: { projectId?: string; findingId?: string }) {
  const { t } = useI18n();
  const workspace = useWorkspace();
  const projectId = requestedProjectId || workspace.projectId;
  return <>
    <PageHeading title={t.validation.title} description={t.validation.subtitle} />
    <div className="notice"><Info size={18} aria-hidden="true" />{t.validation.note}</div>
    {!requestedProjectId && workspace.isPending ? <Loading /> : !requestedProjectId && workspace.isError ? <ErrorState retry={workspace.refetch} /> : !projectId ? <Empty title={t.common.noProject} /> : <ValidationProject key={projectId} projectId={projectId} findingId={findingId} />}
  </>;
}
