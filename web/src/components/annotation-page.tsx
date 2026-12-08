"use client";
import Link from "next/link";
import { useId, useRef, useState } from "react";
import { useIsFetching, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import { annotationApi, uncertainAnnotationWrite } from "@/lib/api/annotation";
import type { AnnotationMode, AnnotationSchema, AnnotationTask, TaskCreate } from "@/lib/api/annotation-types";
import type { DocumentRecord } from "@/lib/api/types";
import { annotationCopy, schemaLabel } from "@/lib/annotation-copy";
import { formatNumber } from "@/lib/number-format";
import { AnnotationProblem } from "./annotation-problem";
import { DisplayDate } from "./display-date";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { useI18n } from "./i18n-provider";
import { useWorkspace } from "./providers";
import { useAccessRefusal } from "./use-access-refusal";
import { useUnsavedDeparture } from "./use-unsaved-departure";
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
      <td>{schemaLabel(copy, task.schema)}</td>
      <td><ModeBadge mode={task.mode} /></td>
      <td className="tabular-nums">
        {formatNumber(p.docs)} {copy.docsCount} · A {formatNumber(p.labelled_by_A)} · B {formatNumber(p.labelled_by_B)} · {copy.disputed} {formatNumber(p.disputed)} · {copy.resolved} {formatNumber(p.resolved)}
      </td>
      <td><DisplayDate value={task.created_at} /></td>
    </tr>
  );
}

function taskSettings(project: string | undefined, schema: AnnotationSchema, mode: AnnotationMode, guideline: string, samplePages: string, annotators: string) {
  return JSON.stringify([project ?? null, schema, mode, guideline, samplePages, annotators]);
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
  const sampleInput = useRef<HTMLInputElement>(null);
  const sampleErrorId = useId();
  const [sampleInvalid, setSampleInvalid] = useState(false);
  const [annotators, setAnnotators] = useState<"1" | "2">("2");
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const [formError, setFormError] = useState<"nameRequired" | "pickDocuments">();
  const nameInput = useRef<HTMLInputElement>(null);
  const documentGroup = useRef<HTMLFieldSetElement>(null);
  const formErrorId = useId();
  // Defaults can arrive asynchronously from the workspace; only an explicit
  // project choice belongs to the draft. Retained settings become clean when
  // the server acknowledges creation, independently of the list refresh.
  const settings = taskSettings(picked, schema, mode, guideline, samplePages, annotators);
  const [savedSettings, setSavedSettings] = useState(settings);
  useUnsavedDeparture(!!name || Object.values(chosen).some(Boolean) || settings !== savedSettings, copy.leaveUnsaved);
  const sending = useRef(false);
  const [outcomeUnknown, setOutcomeUnknown] = useState(false);
  const [createdTaskId, setCreatedTaskId] = useState<string>();
  const tasksRefreshing = useIsFetching({ queryKey: ["annotation-tasks"] }) > 0;
  const projectId = picked ?? defaultProject;
  const documents = useQuery({
    queryKey: ["documents", projectId],
    queryFn: () => api.documents(projectId),
    enabled: !!projectId,
  });
  const refusal = useAccessRefusal(["documents", projectId], documents.error);
  const documentsReadBlocked = documents.isPending || documents.isError || !!refusal;
  const eligible: DocumentRecord[] = (refusal ? [] : documents.data ?? []).filter((d) => d.doc_type === SCHEMA_DOC_TYPE[schema]);
  const usable = (d: DocumentRecord) => schema !== "boq_v1" || d.page_count !== null;
  const selectedIds = eligible.filter((d) => chosen[d.id] && usable(d)).map((d) => d.id);
  const create = useMutation({
    mutationFn: (input: TaskCreate) => annotationApi.createTask(input),
    onSuccess: async (task, input) => {
      // Creation is already acknowledged; discovering it must not depend on
      // a second request that may fail or remain pending. No list/read cache
      // is revived, and a lost POST response never creates this receipt.
      setCreatedTaskId(task.id);
      setOutcomeUnknown(false);
      setSavedSettings(taskSettings(input.project_id, schema, mode, guideline, samplePages, annotators));
      setName(""); setChosen({}); setFormError(undefined); setSampleInvalid(false);
      await client.invalidateQueries({ queryKey: ["annotation-tasks"] });
    },
    onError: async (error) => {
      if (!uncertainAnnotationWrite(error)) return;
      // Creation is not idempotent: a lost response may hide a committed task.
      // Refresh the authoritative list, keeping the draft and explicit warning.
      setOutcomeUnknown(true);
      await client.invalidateQueries({ queryKey: ["annotation-tasks"] });
    },
    onSettled: () => { sending.current = false; },
    retry: false,
  });
  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (sending.current || documentsReadBlocked) return;
    if (!name.trim()) {
      setFormError("nameRequired");
      nameInput.current?.focus();
      return;
    }
    if (!selectedIds.length) {
      setFormError("pickDocuments");
      const firstDocument = documentGroup.current?.querySelector<HTMLInputElement>('input[name="document"]:not(:disabled)');
      (firstDocument ?? documentGroup.current)?.focus();
      return;
    }
    setFormError(undefined);
    // Sampling is frozen on creation: never silently clamp, truncate or replace
    // the size the annotator entered with a different experimental setting.
    const sampleCount = Number(samplePages);
    if (schema === "boq_v1" && (!Number.isInteger(sampleCount) || sampleCount < 1 || sampleCount > 20)) {
      setSampleInvalid(true);
      sampleInput.current?.focus();
      return;
    }
    setSampleInvalid(false);
    // The workspace selector can change outside this disabled form while saving.
    // Keep the displayed project and retry draft attached to the sent request.
    setPicked(projectId);
    sending.current = true;
    setCreatedTaskId(undefined);
    create.mutate({
      name: name.trim(), project_id: projectId, document_ids: selectedIds, schema, mode,
      guideline_version: guideline.trim() || "ag-1",
      annotators_required: annotators === "1" ? 1 : 2,
      ...(schema === "boq_v1" ? { boq_sample_pages: sampleCount } : {}),
    });
  }
  return (
    <form className="panel ann-create" noValidate onSubmit={submit} aria-labelledby="ann-create-title" aria-busy={create.isPending}>
      <h2 id="ann-create-title">{copy.createTask}</h2>
      {createdTaskId && <p className="notice" role="status" data-task-created>
        {copy.taskCreated}{" "}<Link className="table-link" href={`/research/annotation/${encodeURIComponent(createdTaskId)}`}>{copy.open}</Link>
      </p>}
      {outcomeUnknown && <p className="notice" role="status" data-create-uncertain>
        {copy.createOutcomeUnknown}{" "}
        <Button type="button" variant="outline" disabled={create.isPending || tasksRefreshing}
          onClick={() => { void client.invalidateQueries({ queryKey: ["annotation-tasks"] }); }}>{copy.refresh}</Button>
      </p>}
      <fieldset className="ann-fields" disabled={create.isPending} aria-labelledby="ann-create-title">
        {!projects.length && <p className="muted">{copy.noProjects}</p>}
        <div className="ann-grid">
          <label>{copy.taskName}<input ref={nameInput} name="task-name" value={name}
            aria-invalid={formError === "nameRequired"} aria-describedby={formError === "nameRequired" ? formErrorId : undefined}
            onChange={(e) => { setName(e.target.value); if (formError === "nameRequired") setFormError(undefined); }} maxLength={200} required /></label>
          <label>{copy.project}
            <select name="project" value={projectId} onChange={(e) => { setPicked(e.target.value); setChosen({}); setFormError(undefined); }}>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label>{copy.schema}
            <select name="schema" value={schema} onChange={(e) => { setSchema(e.target.value as AnnotationSchema); setChosen({}); setSampleInvalid(false); setFormError(undefined); }}>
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
            <label>{copy.boqSamplePages}
              <input ref={sampleInput} name="sample-pages" type="number" min={1} max={20} step={1} required value={samplePages}
                aria-invalid={sampleInvalid} aria-describedby={sampleInvalid ? sampleErrorId : undefined}
                onChange={(e) => { setSamplePages(e.target.value); setSampleInvalid(false); }} />
              {sampleInvalid && <span id={sampleErrorId} className="error" role="alert">{copy.samplePagesInvalid}</span>}
            </label>
          )}
        </div>
        <p className="muted" id="ann-annotators-help">{copy.annotatorsHelp}</p>
        <p className="muted">{mode === "blind" ? copy.modeBlindNote : copy.modeAssistedNote}</p>
        <fieldset ref={documentGroup} className="ann-docs" tabIndex={-1}
          aria-invalid={formError === "pickDocuments"} aria-describedby={formError === "pickDocuments" ? formErrorId : undefined}>
          <legend>{copy.documentsPick} · {copy.selected}: {formatNumber(selectedIds.length)}</legend>
          <p className="muted">{copy.documentsHint}</p>
          {documents.isPending && !!projectId ? <Loading /> : (refusal || documents.isError) ? <ErrorState error={refusal ?? documents.error} retry={documents.refetch} /> : !eligible.length ? <p>{copy.noMatchingDocuments}</p> : (
            <>
              <Button type="button" variant="ghost" size="sm" onClick={() => { setChosen(Object.fromEntries(eligible.filter(usable).map((d) => [d.id, true]))); if (formError === "pickDocuments" && eligible.some(usable)) setFormError(undefined); }}>{copy.selectAll}</Button>
              <ul className="ann-doc-list">
                {eligible.map((d) => (
                  <li key={d.id}>
                    <label className="ann-check">
                      <input type="checkbox" name="document" value={d.id} disabled={!usable(d)} checked={!!chosen[d.id] && usable(d)}
                        onChange={(e) => { setChosen((c) => ({ ...c, [d.id]: e.target.checked })); if (formError === "pickDocuments") setFormError(undefined); }} />
                      <span>{d.filename_original}</span>
                      <span className="muted tabular-nums">{d.page_count === null ? "—" : formatNumber(d.page_count)} {copy.colPages.toLowerCase()}</span>
                    </label>
                  </li>
                ))}
              </ul>
            </>
          )}
        </fieldset>
        {formError && <p id={formErrorId} className="error" role="alert">{copy[formError]}</p>}
        <AnnotationProblem error={create.error} />
        <div className="ann-actions">
          <Button type="submit" disabled={create.isPending || documentsReadBlocked || !projectId}>{copy.createTask}</Button>
          {create.isPending && <span role="status">{copy.saving}</span>}
        </div>
      </fieldset>
    </form>
  );
}
