"use client";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { api, USE_MOCKS } from "@/lib/api/client";
import { FINDING_CATEGORIES, type FindingCategory, type FindingsPage } from "@/lib/api/types";
import { ru } from "@/lib/i18n";
import { useWorkspace } from "./providers";
import { ApiProblem } from "./api-problem";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { FindingCard } from "./finding-card";
import { Button } from "./ui/button";

export function ValidationResults({ data }: { data: FindingsPage }) {
  if (!data.run) return <Empty title={ru.validation.notRun} />;
  const run = data.run;
  const categories = [...FINDING_CATEGORIES, ...new Set(data.items.map((f) => f.category).filter((c) => !FINDING_CATEGORIES.includes(c as FindingCategory)))];
  return <>
    <section className="panel validation-run" aria-label={ru.validation.run}>
      <h2>{ru.validation.run}: {ru.validation.runStatuses[run.status as keyof typeof ru.validation.runStatuses] ?? run.status}</h2>
      <dl>
        <div><dt>ID</dt><dd><code>{run.id}</code></dd></div>
        <div><dt>{ru.validation.runRules}</dt><dd>{run.rules_version}</dd></div>
        {run.finished_at && <div><dt>{ru.validation.runTime}</dt><dd>{new Date(run.finished_at).toLocaleString("ru-RU")}</dd></div>}
        <div><dt>{ru.validation.runCount}</dt><dd>{data.counts.total.toLocaleString("ru-RU")}</dd></div>
      </dl>
      {run.status !== "completed" && <div className="error" role="alert"><p>{ru.validation.incomplete}</p>{run.error && <p>{run.error}</p>}</div>}
      {run.status === "completed" && !data.items.length && <p>{ru.validation.noFindings}</p>}
      <p className="small muted">{ru.validation.snapshot}</p>
    </section>
    <div className="findings-groups">
      {categories.map((category) => {
        const findings = data.items.filter((f) => f.category === category);
        return <section key={category} className="panel">
          <div className="panel-toolbar"><h2>{ru.validation.categories[category as FindingCategory] ?? category}</h2><span className="count">{findings.length.toLocaleString("ru-RU")}</span></div>
          {!findings.length ? <div className="quiet-empty">{ru.validation.empty}</div> : findings.map((finding) => <FindingCard key={finding.id} finding={finding} />)}
        </section>;
      })}
    </div>
  </>;
}

function ValidationProject({ projectId }: { projectId: string }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["findings", projectId], queryFn: () => api.findings(projectId) });
  const mutation = useMutation({
    mutationFn: () => api.validate(projectId),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ["findings", projectId] }); },
  });
  return <>
    <div className="validation-actions">
      <Button disabled={mutation.isPending || query.isFetching} onClick={() => mutation.mutate()}>{mutation.isPending ? ru.validation.starting : ru.validation.start}</Button>
      <Button variant="outline" disabled={mutation.isPending || query.isFetching} onClick={() => query.refetch()}>{ru.validation.refresh}</Button>
      <Button asChild variant="outline"><Link href={`/reviews?project=${encodeURIComponent(projectId)}`}>{ru.reviewSession.title}</Link></Button>
    </div>
    {USE_MOCKS && <p className="dataset-note">{ru.validation.mockNote}</p>}
    <ApiProblem error={mutation.error} />
    {query.isPending ? <Loading /> : query.isError ? <ErrorState retry={query.refetch} error={query.error} /> : <ValidationResults data={query.data} />}
  </>;
}

export function ValidationPage() {
  const workspace = useWorkspace();
  return <>
    <PageHeading title={ru.validation.title} description={ru.validation.subtitle} />
    <div className="notice"><Info size={18} aria-hidden="true" />{ru.validation.note}</div>
    {workspace.isPending ? <Loading /> : workspace.isError ? <ErrorState retry={workspace.refetch} /> : !workspace.projectId ? <Empty title={ru.common.noProject} /> : <ValidationProject key={workspace.projectId} projectId={workspace.projectId} />}
  </>;
}
