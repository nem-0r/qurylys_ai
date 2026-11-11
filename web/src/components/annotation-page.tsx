"use client";
import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import { annotationApi } from "@/lib/api/annotation";
import type { AnnotationMode, AnnotationSchema, AnnotationTask } from "@/lib/api/annotation-types";
import type { DocumentRecord } from "@/lib/api/types";
import { annotationCopy } from "@/lib/annotation-copy";
import { formatNumber } from "@/lib/number-format";
import { AnnotationProblem } from "./annotation-problem";
import { DisplayDate } from "./display-date";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { useI18n } from "./i18n-provider";
import { useWorkspace } from "./providers";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export const SCHEMA_DOC_TYPE: Record<AnnotationSchema, string> = { contract_v1: "contract", boq_v1: "boq" };

export function ModeBadge({ mode }: { mode: AnnotationMode }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  return <Badge tone={mode === "blind" ? "info" : "warning"}>{mode === "blind" ? copy.modeBlindShort : copy.modeAssistedShort}</Badge>;
}

export function AnnotationPage() {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const tasks = useQuery({ queryKey: ["annotation-tasks"], queryFn: () => annotationApi.tasks() });
  const workspace = useWorkspace();
  return (
    <>
      <PageHeading
        title={copy.title}
        description={copy.subtitle}
        action={<Link className="button button-outline" href="/research/annotation/guidelines">{copy.guidelines}</Link>}
      />
      <CreateTask projectId={workspace.projectId} projects={workspace.projects} />
      <section className="panel" aria-labelledby="ann-tasks-title">
        <div className="panel-toolbar">
          <h2 id="ann-tasks-title">{copy.tasks}</h2>
          <Button variant="ghost" onClick={() => tasks.refetch()}>{copy.refresh}</Button>
        </div>
        {tasks.isPending ? <Loading /> : tasks.isError ? <ErrorState error={tasks.error} retry={tasks.refetch} /> : !tasks.data.length ? <Empty title={copy.noTasks} /> : (
          <div className="table-scroll">
            <table>
              <thead><tr>
                <th scope="col">{copy.taskName}</th><th scope="col">{copy.schema}</th><th scope="col">{copy.mode}</th>
                <th scope="col">{copy.progress}</th><th scope="col">{copy.created}</th>
              </tr></thead>
              <tbody>{tasks.data.map((task) => <TaskRow key={task.id} task={task} />)}</tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

function TaskRow({ task }: { task: AnnotationTask }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const p = task.progress;
  return (
    <tr>
      <td><Link className="table-link" href={`/research/annotation/${encodeURIComponent(task.id)}`}>{task.name}</Link></td>
      <td><code>{task.schema}</code></td>
      <td><ModeBadge mode={task.mode} /></td>
      <td className="tabular-nums">
        {formatNumber(p.docs)} {copy.docsCount} · A {formatNumber(p.labelled_by_A)} · B {formatNumber(p.labelled_by_B)} · {copy.disputed} {formatNumber(p.disputed)} · {copy.resolved} {formatNumber(p.resolved)}
      </td>
      <td><DisplayDate value={task.created_at} /></td>
    </tr>
  );
}

export function CreateTask({ projectId: defaultProject, projects }: { projectId: string; projects: { id: string; name: string }[] }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [picked, setPicked] = useState<string>();
  const [schema, setSchema] = useState<AnnotationSchema>("contract_v1");
  const [mode, setMode] = useState<AnnotationMode>("blind");
  const [guideline, setGuideline] = useState("ag-1");
  const [samplePages, setSamplePages] = useState("2");
  const [annotators, setAnnotators] = useState<"1" | "2">("2");
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const [formError, setFormError] = useState<string>();
  const projectId = picked ?? defaultProject;
  const documents = useQuery({
    queryKey: ["documents", projectId],
    queryFn: () => api.documents(projectId),
    enabled: !!projectId,
  });
  const eligible: DocumentRecord[] = (documents.data ?? []).filter((d) => d.doc_type === SCHEMA_DOC_TYPE[schema]);
  const usable = (d: DocumentRecord) => schema !== "boq_v1" || d.page_count !== null;
  const selectedIds = eligible.filter((d) => chosen[d.id] && usable(d)).map((d) => d.id);
  const create = useMutation({
    mutationFn: () => annotationApi.createTask({
      name: name.trim(), project_id: projectId, document_ids: selectedIds, schema, mode,
      guideline_version: guideline.trim() || "ag-1",
      annotators_required: annotators === "1" ? 1 : 2,
      ...(schema === "boq_v1" ? { boq_sample_pages: Math.max(1, Math.min(20, Number.parseInt(samplePages, 10) || 2)) } : {}),
    }),
    onSuccess: async () => {
      setName(""); setChosen({}); setFormError(undefined);
      await client.invalidateQueries({ queryKey: ["annotation-tasks"] });
    },
    retry: false,
  });
  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) return setFormError(copy.nameRequired);
    if (!selectedIds.length) return setFormError(copy.pickDocuments);
    setFormError(undefined);
    create.mutate();
  }
  return (
    <form className="panel ann-create" noValidate onSubmit={submit} aria-labelledby="ann-create-title">
      <h2 id="ann-create-title">{copy.createTask}</h2>
      {!projects.length && <p className="muted">{copy.noProjects}</p>}
      <div className="ann-grid">
        <label>{copy.taskName}<input name="task-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required /></label>
        <label>{copy.project}
          <select name="project" value={projectId} onChange={(e) => { setPicked(e.target.value); setChosen({}); }}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label>{copy.schema}
          <select name="schema" value={schema} onChange={(e) => { setSchema(e.target.value as AnnotationSchema); setChosen({}); }}>
            <option value="contract_v1">{copy.schemaContract}</option>
            <option value="boq_v1">{copy.schemaBoq}</option>
          </select>
        </label>
        <label>{copy.mode}
          <select name="mode" value={mode} onChange={(e) => setMode(e.target.value as AnnotationMode)}>
            <option value="blind">{copy.modeBlind}</option>
            <option value="assisted">{copy.modeAssisted}</option>
          </select>
        </label>
        <label>{copy.guidelineVersion}<input name="guideline" value={guideline} onChange={(e) => setGuideline(e.target.value)} maxLength={200} /></label>
        <label>{copy.annotatorsRequired}
          <select name="annotators-required" value={annotators} onChange={(e) => setAnnotators(e.target.value === "1" ? "1" : "2")} aria-describedby="ann-annotators-help">
            <option value="1">{copy.annotatorsOne}</option>
            <option value="2">{copy.annotatorsTwo}</option>
          </select>
        </label>
        {schema === "boq_v1" && (
          <label>{copy.boqSamplePages}<input name="sample-pages" type="number" min={1} max={20} value={samplePages} onChange={(e) => setSamplePages(e.target.value)} /></label>
        )}
      </div>
      <p className="muted" id="ann-annotators-help">{copy.annotatorsHelp}</p>
      <p className="muted">{mode === "blind" ? copy.modeBlindNote : copy.modeAssistedNote}</p>
      <fieldset className="ann-docs">
        <legend>{copy.documentsPick} · {copy.selected}: {formatNumber(selectedIds.length)}</legend>
        <p className="muted">{copy.documentsHint}</p>
        {documents.isPending && !!projectId ? <Loading /> : documents.isError ? <ErrorState error={documents.error} retry={documents.refetch} /> : !eligible.length ? <p>{copy.noMatchingDocuments}</p> : (
          <>
            <Button type="button" variant="ghost" size="sm" onClick={() => setChosen(Object.fromEntries(eligible.filter(usable).map((d) => [d.id, true])))}>{copy.selectAll}</Button>
            <ul className="ann-doc-list">
              {eligible.map((d) => (
                <li key={d.id}>
                  <label className="ann-check">
                    <input type="checkbox" name="document" value={d.id} disabled={!usable(d)} checked={!!chosen[d.id] && usable(d)}
                      onChange={(e) => setChosen((c) => ({ ...c, [d.id]: e.target.checked }))} />
                    <span>{d.filename_original}</span>
                    <span className="muted tabular-nums">{d.page_count === null ? "—" : formatNumber(d.page_count)} {copy.colPages.toLowerCase()}</span>
                  </label>
                </li>
              ))}
            </ul>
          </>
        )}
      </fieldset>
      {formError && <p className="error" role="alert">{formError}</p>}
      <AnnotationProblem error={create.error} />
      <div className="ann-actions">
        <Button type="submit" disabled={create.isPending || !projectId}>{copy.createTask}</Button>
      </div>
    </form>
  );
}
