"use client";
import Link from "next/link";
import { useId, useRef, useState, type KeyboardEvent } from "react";
import { useIsFetching, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { annotationApi, uncertainAnnotationWrite } from "@/lib/api/annotation";
import type { AnnotatorRole, DocumentStatus, TaskDetail, TaskDocument } from "@/lib/api/annotation-types";
import { languageBucket, languageOrder, loadAnnotatorName, saveAnnotatorName } from "@/lib/annotation";
import { annotationCopy, languageLabel, schemaLabel, type AnnotationCopy } from "@/lib/annotation-copy";
import type { BadgeTone } from "@/lib/status";
import { formatNumber } from "@/lib/number-format";
import { enumLabel } from "@/lib/enum-label";
import { AnnotationDisputes } from "./annotation-disputes";
import { AnnotationExport } from "./annotation-export";
import { AnnotationMetrics } from "./annotation-metrics";
import { ModeBadge } from "./annotation-page";
import { AnnotationProblem, problemSlug } from "./annotation-problem";
import { DisplayDate } from "./display-date";
import { Loading, PageHeading } from "./feedback";
import { useI18n } from "./i18n-provider";
import { useAccessRefusal } from "./use-access-refusal";
import { Ident } from "./ident";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

type Section = "documents" | "disputes" | "metrics";
const STATUS: Record<DocumentStatus, { tone: BadgeTone; key: keyof AnnotationCopy }> = {
  unassigned: { tone: "muted", key: "statusUnassigned" },
  in_progress: { tone: "info", key: "statusInProgress" },
  disputed: { tone: "warning", key: "statusDisputed" },
  resolved: { tone: "success", key: "statusResolved" },
};

export function AnnotationTaskPage({ taskId }: { taskId: string }) {
  // Keep local panels and drafts scoped to one task across cached route changes.
  return <TaskPage key={taskId} taskId={taskId} />;
}

function TaskPage({ taskId }: { taskId: string }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const [section, setSection] = useState<Section>("documents");
  const [visited, setVisited] = useState<Set<Section>>(() => new Set(["documents"]));
  const [tabStop, setTabStop] = useState<Section>("documents");
  const task = useQuery({ queryKey: ["annotation-task", taskId], queryFn: () => annotationApi.task(taskId) });
  const refusal = useAccessRefusal(["annotation-task", taskId], task.error);
  if (task.isPending) return <Loading />;
  if (refusal || !task.data) return <>
    <AnnotationProblem error={refusal ?? task.error} />
    <Button type="button" variant="outline" disabled={task.isFetching} onClick={() => { void task.refetch(); }}>{copy.refresh}</Button>
  </>;
  const data = task.data;
  const p = data.progress;
  const sections: [Section, string][] = [["documents", copy.sectionDocuments], ["disputes", copy.sectionDisputes], ["metrics", copy.sectionMetrics]];
  function navigateTabs(event: KeyboardEvent<HTMLButtonElement>, id: Section) {
    if (event.nativeEvent.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
    const index = sections.findIndex(([key]) => key === id);
    const target = event.key === "Home" ? 0 : event.key === "End" ? sections.length - 1
      : event.key === "ArrowRight" ? (index + 1) % sections.length
      : event.key === "ArrowLeft" ? (index + sections.length - 1) % sections.length : null;
    if (target === null) return;
    event.preventDefault();
    // Manual activation keeps arrow navigation from unmounting an unsaved form.
    setTabStop(sections[target][0]);
    event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[target]?.focus();
  }
  return (
    <>
      <PageHeading
        eyebrow={schemaLabel(copy, data.schema)}
        title={data.name}
        description={data.mode === "blind" ? copy.modeBlindNote : copy.modeAssistedNote}
        action={<div className="ann-actions">
          <Link className="button button-outline" href="/research/annotation">{copy.taskBack}</Link>
          <Link className="button button-outline" href="/research/annotation/guidelines">{copy.guidelines}</Link>
        </div>}
      />
      <dl className="config-grid">
        <div><dt>{copy.mode}</dt><dd><ModeBadge mode={data.mode} /></dd></div>
        <div><dt>{copy.guidelineVersion}</dt><dd><Ident value={data.guideline_version} /></dd></div>
        <div><dt>{copy.created}</dt><dd><DisplayDate value={data.created_at} /></dd></div>
        <div><dt>{copy.progress}</dt><dd className="tabular-nums">
          {formatNumber(p.docs)} {copy.docsCount} · {copy.byA} {formatNumber(p.labelled_by_A)} · {copy.byB} {formatNumber(p.labelled_by_B)} · {copy.disputed} {formatNumber(p.disputed)} · {copy.resolved} {formatNumber(p.resolved)}
        </dd></div>
      </dl>
      {task.isError && <p className="notice" role="status">{copy.taskRefreshFailed} <Button type="button" variant="outline" disabled={task.isFetching} onClick={() => { void task.refetch(); }}>{copy.refresh}</Button></p>}
      <AnnotationExport taskId={data.id} readBlocked={task.isError} />
      <div className="ann-tabs" role="tablist" aria-label={copy.sections}>
        {sections.map(([id, label]) => (
          <button key={id} role="tab" type="button" id={`ann-tab-${id}`} aria-selected={section === id} aria-controls={`ann-panel-${id}`}
            tabIndex={tabStop === id ? 0 : -1} onFocus={() => setTabStop(id)} onKeyDown={(event) => navigateTabs(event, id)}
            className={`ann-tab${section === id ? " active" : ""}`} onClick={() => { setTabStop(id); setSection(id); setVisited((current) => new Set([...current, id])); }}>{label}</button>
        ))}
      </div>
      {/* Lazy mounting avoids unused reads; hiding visited panels retains local
          drafts and pending mutation guards without persisting private input. */}
      {sections.map(([id]) => (
        <div key={id} role="tabpanel" tabIndex={0} hidden={section !== id} id={`ann-panel-${id}`} aria-labelledby={`ann-tab-${id}`}>
          {visited.has(id) && (id === "documents" ? <DocumentsSection task={data} readBlocked={task.isError} />
            : id === "disputes" ? <AnnotationDisputes task={data} readBlocked={task.isError} />
            : <AnnotationMetrics task={data} readBlocked={task.isError} />)}
        </div>
      ))}
    </>
  );
}

function DocumentsSection({ task, readBlocked }: { task: TaskDetail; readBlocked: boolean }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const client = useQueryClient();
  const [name, setName] = useState(() => (typeof window === "undefined" ? "" : loadAnnotatorName()));
  const [nameError, setNameError] = useState(false);
  const nameInput = useRef<HTMLInputElement>(null);
  const nameErrorId = useId();
  const assigning = useRef(false);
  // Resolve each possible write independently: another role's acknowledged
  // assignment cannot prove what happened to a lost response.
  const [uncertainAssignments, setUncertainAssignments] = useState<string[]>([]);
  const assignmentKey = (input: { document_id: string; role: AnnotatorRole }) => JSON.stringify([input.document_id, input.role]);
  const taskRefreshing = useIsFetching({ queryKey: ["annotation-task", task.id], exact: true }) > 0;
  const refreshAssignments = () => client.invalidateQueries({ queryKey: ["annotation-task", task.id], exact: true });
  const [language, setLanguage] = useState("");
  const languages = languageOrder([...new Set(task.documents.map((d) => languageBucket(d.language)))]);
  const documents = language ? task.documents.filter((d) => languageBucket(d.language) === language) : task.documents;
  const assign = useMutation({
    mutationFn: (input: { document_id: string; role: AnnotatorRole; annotator: string }) =>
      annotationApi.assign(task.id, input),
    onSuccess: async (assignment, input) => {
      setUncertainAssignments((current) => current.filter((key) => key !== assignmentKey(input)));
      const key = ["annotation-task", task.id];
      // Keep the acknowledged identity even if the follow-up GET fails. A
      // mutation must never turn a failed/refused read into a successful one,
      // or replace an assignment already observed by a newer task read.
      if (client.getQueryState(key)?.status === "success") {
        client.setQueryData<TaskDetail>(key, (current) => current && ({
          ...current,
          documents: current.documents.map((doc) => doc.document_id !== assignment.document_id || doc.assignments.some((a) => a.role === assignment.role)
            ? doc : { ...doc, assignments: [...doc.assignments, assignment], status: doc.status === "unassigned" && !assignment.submitted ? "in_progress" : doc.status }),
        }));
      }
      await refreshAssignments();
    },
    onError: async (error, input) => {
      if (uncertainAnnotationWrite(error)) {
        setUncertainAssignments((current) => [...new Set([...current, assignmentKey(input)])]);
        // A lost response may hide a committed assignment. GET only; never replay.
        await refreshAssignments();
      } else if (["role-taken", "annotator-already-assigned"].includes(problemSlug(error))) {
        // Another tab's assignment makes the local task stale even though this
        // POST was refused. Read its identity/role without replaying the write.
        await refreshAssignments();
      }
    },
    onSettled: () => { assigning.current = false; },
    retry: false,
  });
  function run(documentId: string, role: AnnotatorRole) {
    if (readBlocked || assigning.current) return;
    if (!name.trim()) {
      setNameError(true);
      nameInput.current?.focus();
      return;
    }
    setNameError(false);
    assigning.current = true;
    saveAnnotatorName(name.trim());
    assign.mutate({ document_id: documentId, role, annotator: name.trim() });
  }
  return (
    <section className="panel" aria-labelledby="ann-docs-title">
      <h2 id="ann-docs-title">{copy.sectionDocuments}</h2>
      <label className="ann-name">{copy.annotatorName}
        <input ref={nameInput} name="annotator" value={name} aria-invalid={nameError} aria-describedby={nameError ? nameErrorId : undefined} onChange={(e) => { setName(e.target.value); setNameError(false); }} maxLength={200} />
        <span className="muted">{copy.annotatorNameHint}</span>
      </label>
      {nameError && <p id={nameErrorId} className="error" role="alert">{copy.nameRequiredAssign}</p>}
      <AnnotationProblem error={assign.error} />
      {uncertainAssignments.length > 0 && <p className="notice" role="status" data-assignment-uncertain>
        {copy.assignmentOutcomeUnknown}{" "}
        <Button type="button" variant="outline" disabled={taskRefreshing || assign.isPending} onClick={() => { void refreshAssignments(); }}>{copy.refresh}</Button>
      </p>}
      <label className="inline-label">{copy.langFilter}
        <select name="document-language" value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="">{copy.langFilterAll}</option>
          {languages.map((l) => <option key={l} value={l}>{languageLabel(copy, l)}</option>)}
        </select>
      </label>
      <div className="table-scroll">
        <table>
          <thead><tr>
            <th scope="col">{copy.colDocument}</th><th scope="col">{copy.colLanguage}</th><th scope="col">{copy.colPages}</th>
            {task.schema === "boq_v1" && <th scope="col">{copy.colSample}</th>}
            <th scope="col">{copy.colAssignments}</th><th scope="col">{copy.colStatus}</th><th scope="col">{copy.colActions}</th>
          </tr></thead>
          <tbody>
            {documents.map((doc) => <DocRow key={doc.document_id} task={task} doc={doc} name={name} busy={assign.isPending || readBlocked} assign={run} />)}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function DocRow({ task, doc, name, busy, assign }: { task: TaskDetail; doc: TaskDocument; name: string; busy: boolean; assign: (id: string, role: AnnotatorRole) => void }) {
  const { locale, t } = useI18n();
  const copy = annotationCopy(locale);
  const status = STATUS[doc.status];
  const roles: readonly AnnotatorRole[] = task.annotators_required === 1 ? ["A"] : ["A", "B"];
  const byRole = (role: AnnotatorRole) => doc.assignments.find((a) => a.role === role);
  return (
    <tr>
      <td><strong>{doc.filename}</strong> <span className="muted">{enumLabel({ contract: t.projects.contract, boq: t.projects.boq }, doc.doc_type, t.ui.unknownDocType)}</span></td>
      <td data-language={languageBucket(doc.language)}>{languageLabel(copy, languageBucket(doc.language))}</td>
      <td className="tabular-nums">{doc.pages === null ? "—" : formatNumber(doc.pages)}</td>
      {task.schema === "boq_v1" && <td className="tabular-nums">{doc.sampled_pages?.map((p) => formatNumber(p)).join(", ") ?? "—"}</td>}
      <td>
        {roles.map((role) => {
          const a = byRole(role);
          return (
            <div key={role} className="ann-assignment">
              <strong>{role}</strong>{" "}
              {a ? <>
                <span>{a.annotator}</span> <Badge tone={a.submitted ? "success" : "info"}>{a.submitted ? copy.submittedMark : copy.inProgressMark}</Badge>{" "}
                <Link className="table-link" href={`/research/annotation/${encodeURIComponent(task.id)}/work?document=${encodeURIComponent(doc.document_id)}&annotator=${encodeURIComponent(a.annotator)}&role=${role}`}>{copy.openWorkspace}</Link>
              </> : <span className="muted">{copy.notAssigned}</span>}
            </div>
          );
        })}
      </td>
      <td><Badge tone={status.tone}>{copy[status.key]}</Badge></td>
      <td>
        <div className="ann-actions">
          {roles.map((role) => (
            <Button key={role} type="button" size="sm" variant="outline" disabled={busy || !!byRole(role)}
              aria-label={`${copy.assignAs} ${role}${name.trim() ? `: ${name.trim()}` : ""} · ${doc.filename}`} onClick={() => assign(doc.document_id, role)}>
              {copy.assignAs} {role}
            </Button>
          ))}
        </div>
      </td>
    </tr>
  );
}
