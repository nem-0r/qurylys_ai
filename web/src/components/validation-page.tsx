"use client";
import { formatNumber } from "@/lib/number-format";
import { DisplayDate } from "./display-date";
import { useI18n } from "./i18n-provider";
import { enumLabel } from "@/lib/enum-label";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { api, ApiError, USE_MOCKS } from "@/lib/api/client";
import { FINDING_CATEGORIES, type FindingCategory, type FindingFilters, type FindingsPage } from "@/lib/api/types";
import { useWorkspace } from "./providers";
import { ApiProblem } from "./api-problem";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { FindingCard } from "./finding-card";
import { FINDING_TONES, statusTone, VALIDATION_RUN_TONES } from "@/lib/status";
import { Badge } from "./ui/badge";
import { StatusSummary } from "./ui/status-summary";
import { Button } from "./ui/button";
import { validationActionKey } from "@/lib/validation";
import { useAccessRefusal } from "./use-access-refusal";

export function ValidationResults({ data, findingId, paged = false, filtered = false }: { data: FindingsPage; findingId?: string; paged?: boolean; filtered?: boolean }) {
  const { t, locale } = useI18n();
  if (!data.run) return <Empty title={t.validation.notRun} />;
  const run = data.run;
  const items = findingId ? data.items.filter((finding) => finding.id === findingId) : data.items;
  const categories = [...FINDING_CATEGORIES, ...new Set(items.map((f) => f.category).filter((c) => !FINDING_CATEGORIES.includes(c as FindingCategory)))].filter((category) => (!findingId && !filtered) || items.some((finding) => finding.category === category));
  return <>
    <section className="panel validation-run" aria-label={t.validation.run}>
      <h2>{t.validation.run}: <Badge tone={statusTone(VALIDATION_RUN_TONES, run.status)} live={run.status === "running"}>{enumLabel(t.validation.runStatuses, run.status, t.ui.unknownStatus)}</Badge></h2>
      <dl>
        <div><dt>ID</dt><dd><code>{run.id}</code></dd></div>
        <div><dt>{t.validation.runRules}</dt><dd>{run.rules_version}</dd></div>
        {run.finished_at && <div><dt>{t.validation.runTime}</dt><dd><DisplayDate value={run.finished_at} /></dd></div>}
        <div><dt>{t.validation.runCount}</dt><dd>{formatNumber(data.counts.total)}</dd></div>
      </dl>
      {run.status !== "completed" && <div className="error" role="alert"><p>{t.validation.incomplete}</p></div>}
      {run.status === "completed" && data.counts.total === 0 && <p>{t.validation.noFindings}</p>}
      <p className="small muted">{t.validation.snapshot}</p>
    </section>
    <StatusSummary label={t.ui.findingStatuses} items={Object.entries(data.counts.by_status).map(([status, count]) => ({ key: status, label: enumLabel(t.validation.statuses, status, t.ui.unknownStatus), count, tone: statusTone(FINDING_TONES, status) }))} />
    <div className="findings-groups">
      {filtered && <p className="small muted">{t.validation.filterHelp}</p>}
      {filtered && !items.length && <p role="status">{t.validation.filterEmpty}</p>}
      {paged && <p className="small muted">{t.validation.pageCategories}</p>}
      {findingId && <p role="status">{items.length ? (locale === "kk" ? "Таңдалған ескерту" : "Выбранное замечание") : (locale === "kk" ? "Бұл тексеруде ескерту табылмады." : "Замечание не найдено в текущей проверке.")} <Link className="text-link" href={`/validation?${new URLSearchParams({ project: run.project_id })}`}>{t.validation.title}</Link></p>}
      {categories.map((category) => {
        const findings = items.filter((f) => f.category === category);
        return <section key={category} className="panel">
          <div className="panel-toolbar"><h2>{enumLabel(t.validation.categories, category, t.ui.unknownCategory)}</h2><span className="count">{formatNumber(findings.length)}</span></div>
          {!findings.length ? <div className="quiet-empty">{t.validation.empty}</div> : findings.map((finding) => <FindingCard key={finding.id} finding={finding} />)}
        </section>;
      })}
    </div>
  </>;
}

// A new latest run remounts this view; every cursor remains pinned to one run.
function PagedValidationResults({ first, busy }: { first: FindingsPage; busy: boolean }) {
  const { t } = useI18n();
  const [filters, setFilters] = useState<FindingFilters>({});
  const [accessDenied, setAccessDenied] = useState(false);
  const firstFilter = useRef<HTMLSelectElement>(null);
  const active = Object.values(filters).some(Boolean);
  const facets = [
    { name: "category", label: t.validation.filterCategory, counts: first.counts.by_category, labels: t.validation.categories, fallback: t.ui.unknownCategory },
    { name: "severity", label: t.validation.filterSeverity, counts: first.counts.by_severity, labels: t.validation.severity, fallback: t.ui.unknownStatus },
    { name: "status", label: t.validation.filterStatus, counts: first.counts.by_status, labels: t.validation.statuses, fallback: t.ui.unknownStatus },
  ] as const;
  return <>
    {!accessDenied && <fieldset className="panel form-stack" disabled={busy}>
      <legend>{t.validation.filters}</legend>
      {facets.map(({ name, label, counts, labels, fallback }) => <label key={name}>
        {label}
        <select ref={name === "category" ? firstFilter : undefined} name={`finding_${name}`} value={filters[name] ?? ""} onChange={(event) => setFilters((previous) => ({ ...previous, [name]: event.target.value || undefined }))}>
          <option value="">{t.common.all}</option>
          {Object.entries({ ...counts, ...(filters[name] ? { [filters[name]!]: counts[filters[name]!] ?? 0 } : {}) }).filter(([value, count]) => count > 0 || value === filters[name]).map(([value, count]) => <option key={value} value={value}>{enumLabel(labels, value, fallback)} ({formatNumber(count)})</option>)}
        </select>
      </label>)}
      {active && <Button variant="outline" type="button" onClick={() => {
        setFilters({});
        // The reset control disappears; keep keyboard readers inside the filters.
        firstFilter.current?.focus();
      }}>{t.validation.filterReset}</Button>}
    </fieldset>}
    <ValidationPagination key={JSON.stringify(filters)} first={first} busy={busy} filters={filters} onAccessDenied={setAccessDenied} />
  </>;
}

function ValidationPagination({ first, busy, filters, onAccessDenied }: { first: FindingsPage; busy: boolean; filters: FindingFilters; onAccessDenied: (denied: boolean) => void }) {
  const { t } = useI18n();
  const [history, setHistory] = useState<{ cursor: string; offset: number }[]>([]);
  const current = history.at(-1);
  const region = useRef<HTMLDivElement>(null);
  const resultsId = useId();
  const focusOwner = useRef<Element | null>(null);
  const run = first.run!;
  const filtered = Object.values(filters).some(Boolean);
  const remote = !!current || filtered;
  const query = useQuery({
    queryKey: ["findings", run.project_id, "page", run.id, current?.cursor, filters],
    enabled: remote,
    queryFn: async ({ signal }) => {
      const page = await api.findingsPage(run.project_id, { ...(current ? { cursor: current.cursor } : {}), run_id: run.id, ...filters }, signal);
      if (page.run?.id !== run.id || page.run.project_id !== run.project_id) throw new Error("Validation run changed during pagination");
      return page;
    },
  });
  const refusal = useAccessRefusal(["findings", run.project_id, "page", run.id, current?.cursor, filters], query.error);
  const denied = remote && !!refusal;
  useEffect(() => { onAccessDenied(denied); }, [denied, onAccessDenied]);
  const data = denied ? undefined : remote ? query.data : first;
  const loading = remote && query.isPending;
  useEffect(() => {
    const owner = focusOwner.current;
    if (!owner || loading) return;
    focusOwner.current = null;
    // A slow page read must not interrupt someone who has moved to filters or
    // another control. Removed controls may leave focus on body after rendering.
    if (document.activeElement === owner || (!owner.isConnected && document.activeElement === document.body)) {
      region.current?.focus();
    }
  }, [current, loading]);
  const cycle = !!data?.next_cursor && history.some((entry) => entry.cursor === data.next_cursor);
  const blocked = busy || (remote && query.isFetching);
  const navigation = !denied && (data?.next_cursor || current) && <div className="documents-navigation" role="group" aria-label={t.validation.navigation}>
    <Button variant="outline" size="sm" disabled={!current || blocked} aria-controls={resultsId} onClick={() => {
      focusOwner.current = document.activeElement;
      setHistory((previous) => previous.slice(0, -1));
    }}>{t.ui.previousPage}</Button>
    <p role="status" className="small muted">{t.validation.visibleFindings}: {data?.items.length ? `${formatNumber(((current?.offset ?? 0) + 1))}–${formatNumber(((current?.offset ?? 0) + data.items.length))}` : "—"}{!filtered && <> / {formatNumber((data ?? first).counts.total)}</>}</p>
    <Button variant="outline" size="sm" disabled={!data?.next_cursor || cycle || blocked || loading || (!!remote && query.isError)} aria-controls={resultsId} onClick={() => {
      if (!data?.next_cursor || cycle) return;
      focusOwner.current = document.activeElement;
      setHistory((previous) => previous.at(-1)?.cursor === data.next_cursor ? previous : [...previous, { cursor: data.next_cursor!, offset: (current?.offset ?? 0) + data.items.length }]);
    }}>{t.ui.nextPage}</Button>
  </div>;
  return <div ref={region} id={resultsId} role="region" aria-label={t.validation.title} tabIndex={-1}>
    {navigation}
    {cycle && <p role="alert" className="error">{t.validation.paginationError}</p>}
    {remote && query.isError && <>
      {data && <p role="status">{t.validation.resultsRefreshUncertain}</p>}
      <ErrorState error={query.error} retry={() => {
        region.current?.focus();
        return query.refetch();
      }} />
    </>}
    {loading ? <Loading /> : data && <ValidationResults key={current?.cursor ?? "first"} data={data} filtered={filtered} paged={!!data.next_cursor || !!current} />}
    {navigation}
  </div>;
}

function ValidationProject({ projectId, findingId }: { projectId: string; findingId?: string }) {
  const { t } = useI18n();
  const client = useQueryClient();
  const results = useRef<HTMLDivElement>(null);
  const query = useQuery({
    queryKey: findingId ? ["findings", projectId, "linked", findingId] : ["findings", projectId, "list"],
    queryFn: async ({ signal }) => {
      const page = await api.findingsPage(projectId, {}, signal);
      signal.throwIfAborted();
      if (!findingId) return page;
      // Resolve a deep link without walking every cursor. Keep latest-run semantics.
      try {
        const finding = await api.finding(findingId, signal);
        signal.throwIfAborted();
        return { ...page, items: finding.project_id === projectId && finding.validation_run_id === page.run?.id ? [finding] : [], next_cursor: null };
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return { ...page, items: [], next_cursor: null };
        throw error;
      }
    },
  });
  const refusal = useAccessRefusal(findingId ? ["findings", projectId, "linked", findingId] : ["findings", projectId, "list"], query.error);
  const denied = !!refusal;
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
      <Button disabled={busy || query.isFetching || denied} onClick={() => {
        // MutationCache updates synchronously; React's pending render may follow later.
        if (!client.isMutating({ mutationKey: validationActionKey(projectId) }) && !query.isFetching && !denied) mutation.mutate();
      }}>{running ? t.validation.starting : t.validation.start}</Button>
      <Button variant="outline" disabled={busy || query.isFetching} onClick={() => query.refetch()}>{t.validation.refresh}</Button>
      <Button asChild variant="outline"><Link href={`/reviews?project=${encodeURIComponent(projectId)}`}>{t.reviewSession.title}</Link></Button>
    </div>
    {USE_MOCKS && <p className="dataset-note">{t.validation.mockNote}</p>}
    <ApiProblem error={mutation.error} />
    {mutation.error && (!(mutation.error instanceof ApiError) || mutation.error.status >= 500) && <p role="status" className="small muted">{t.validation.runUncertain}</p>}
    <div ref={results} tabIndex={-1} aria-label={t.validation.title}>
      {query.isError && <>
        {query.data && !denied && <p role="status">{t.validation.resultsRefreshUncertain}</p>}
        <ErrorState retry={() => {
          // The retry control disappears on success; retain keyboard position.
          results.current?.focus();
          return query.refetch();
        }} error={query.error} />
      </>}
      {query.isPending ? <Loading /> : !denied && query.data && <>{findingId || !query.data.run ? <ValidationResults data={query.data} findingId={findingId} /> : <PagedValidationResults key={query.data.run.id} first={query.data} busy={busy} />}</>}
    </div>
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
