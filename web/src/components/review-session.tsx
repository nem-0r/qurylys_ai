"use client";
import { formatNumber } from "@/lib/number-format";
import { useAccessRefusal } from "./use-access-refusal";
import { DisplayDate } from "./display-date";
import { useI18n } from "./i18n-provider";
import { enumLabel } from "@/lib/enum-label";
import { apiErrorCopy } from "@/lib/api-error-copy";
import { statusTone } from "@/lib/status";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, USE_MOCKS } from "@/lib/api/client";
import type { ModelSuggestion, PendingReview, ReviewDecision, ReviewSession, SessionDecisionInput } from "@/lib/api/review-types";
import { publicAnswer } from "@/lib/chat";
import { citationHref } from "@/lib/chat";
import { correctionFieldSeq, resumeReviewedSession, reviewDecisions, reviewRoutesUnavailable, sessionDecision, type CorrectionSnapshot } from "@/lib/reviews";
import { ApiProblem } from "./api-problem";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { FieldValueInputs, correctionValue } from "./field-value-inputs";
import { FindingSummary } from "./finding-card";
import { useWorkspace } from "./providers";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

const sessionHref = (project: string, id?: string) => `/reviews?${new URLSearchParams({ project, ...(id ? { session: id } : {}) })}`;

function sessionAccessRefused(error: unknown) {
  return error instanceof ApiError && [401, 403, 404].includes(error.status);
}

function SessionWait() {
  const { locale } = useI18n();
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  return <p role="status" className="small muted">{locale === "kk" ? "Сервер сессияны дайындауда. Модельдің жауабын күту қажет болуы мүмкін." : "Сервер готовит сессию. Ответ модели может занять некоторое время."} {seconds} {locale === "kk" ? "с" : "с"}</p>;
}

export function SessionStarting({ stage }: { stage?: string }) {
  const { t } = useI18n();
  const text = t.reviewSession;
  return <div role="status" className="review-starting">
    <p className="small muted">{text.startingNote}</p>
    <p>{stage ? enumLabel(text.stages, stage, t.ui.unknownStatus) : text.statuses.starting}</p>
    <progress aria-label={text.statuses.starting} />
  </div>;
}

/** Poll delay while a session is starting: 1 s backing off to 3 s, then steady. */
export function startingPollDelay(attempt: number): number {
  return Math.min(3000, 1000 + attempt * 500);
}

export function ReviewSuggestion({ suggestion }: { suggestion: ModelSuggestion }) {
  const { t } = useI18n();
  const text = t.reviewSession;
  if (suggestion.status !== "ok") return null;
  return <aside className="review-suggestion" aria-label={text.suggestion}>
    <h4>{text.suggestion} · {suggestion.model}</h4>
    <p className="small muted">{text.advisory}</p>
    <p className="review-answer">{publicAnswer(suggestion.text ?? "")}</p>
    <div className="finding-sources">{suggestion.citations?.map((citation, i) => {
      const href = citationHref({ ...citation, kind: "document" });
      return href ? <Link key={`${citation.ref}-${i}`} href={href} className="text-link">{citation.ref} · {t.validation.page} {citation.page_no}</Link> : null;
    })}</div>
  </aside>;
}

export function ReviewSessionSummary({ session }: { session: ReviewSession }) {
  const { t, locale } = useI18n();
  const text = t.reviewSession;
  const report = session.report;
  const publicReport = report ? { ...report, model_assisted_suggestions: report.model_assisted_suggestions.map((suggestion) => ({ ...suggestion, ...(suggestion.text !== undefined ? { text: publicAnswer(suggestion.text) } : {}) })) } : null;
  return <>
    <div className="review-session-status" role="status">
      <h3><Badge tone={statusTone({ completed: "success", stalled: "danger", failed: "danger", starting: "warning", pending_decision: "warning" }, session.status)}>{enumLabel(text.statuses, session.status, t.ui.unknownStatus)}</Badge></h3>
      <dl className="review-progress">
        <div><dt>{text.decisionsMade}</dt><dd>{formatNumber(session.progress.decisions_made)}</dd></div>
        <div><dt>{text.decisionsApplied}</dt><dd>{formatNumber(session.progress.decisions_applied)}</dd></div>
        <div><dt>{text.openCount}</dt><dd>{formatNumber(session.progress.open_in_queue)}</dd></div>
        <div><dt>{text.validation}</dt><dd>{session.progress.validation_status == null ? "—" : enumLabel(t.validation.runStatuses, session.progress.validation_status, t.ui.unknownStatus)}</dd></div>
      </dl>
    </div>
    {session.status === "starting" && <SessionStarting stage={session.progress.stage} />}
    {session.status === "failed" && <div role="alert" className="error">
      <p>{text.failedNote}. {text.failedDetail}</p>
      {session.resumable && <p>{text.recoverFailed}</p>}
    </div>}
    {session.status === "stalled" && <p role="alert" className="error">{session.resumable
      ? (locale === "kk" ? "Сессия үзілді. Сақталған бақылау нүктесінен қалпына келтіруге болады." : "Сессия прервана. Её можно восстановить с сохранённой контрольной точки.")
      : text.stalled}</p>}
    {report && <section className="review-report" aria-label={text.report}>
      <h3>{text.report}</h3>
      {(!report.complete || report.validation_status !== "completed" || report.truncated) ? <p role="alert" className="error">{text.incomplete}</p> : <p>{text.completedNote}</p>}
      {report.truncated && <p>{text.truncated}</p>}
      <p>{text.remaining}: {formatNumber(report.remaining_open.length)}</p>
      <dl className="review-progress">{Object.entries(report.counts.by_status).map(([status, count]) => <div key={status}><dt>{enumLabel(t.validation.statuses, status, t.ui.unknownStatus)}</dt><dd>{formatNumber(count)}</dd></div>)}</dl>
      {report.model_assisted_suggestions.map((suggestion) => <ReviewSuggestion key={suggestion.subject_key} suggestion={suggestion} />)}
      <details><summary>{text.fullReport}</summary><pre>{JSON.stringify(publicReport, null, 2)}</pre></details>
    </section>}
    <details className="finding-history" open={session.history.length > 0}>
      <summary>{text.history} ({formatNumber(session.history.length)})</summary>
      {!session.history.length ? <p>{text.noHistory}</p> : <ol>{session.history.map((entry) => <li key={entry.seq}>
        <strong>{enumLabel(text.decisions, entry.decision, t.ui.unknownResult)} · {enumLabel(text.outcomes, entry.outcome, t.ui.unknownResult)}</strong>
        <div className="small muted"><DisplayDate value={entry.decided_at} /> · {entry.actor} · <code>{entry.rule_id}</code></div>
        {entry.comment && <p>{entry.comment}</p>}
        {entry.corrected_value !== null && <p className="field-raw">{entry.corrected_value}</p>}
        {entry.problem && <p className="error">{apiErrorCopy({ status: entry.problem.status, title: "", type: `urn:qurylys:${entry.problem.slug}` }, locale)}</p>}
      </li>)}</ol>}
    </details>
  </>;
}

export function ReviewDecisionForm({ pending, projectId, busy, submit }: { pending: PendingReview; projectId: string; busy: boolean; submit: (input: SessionDecisionInput, snapshot?: CorrectionSnapshot) => void }) {
  const { t } = useI18n();
  const text = t.reviewSession;
  const options = reviewDecisions(pending);
  const [decision, setDecision] = useState<ReviewDecision>(options[0]);
  const [fieldId, setFieldId] = useState(pending.finding.field_ids[0] ?? "");
  const [error, setError] = useState<Error>();
  const heading = useRef<HTMLHeadingElement>(null);
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  const fields = useQuery({
    queryKey: ["review-fields", projectId, pending.finding.id, pending.finding.version],
    queryFn: async () => {
      const documents = await api.documents(projectId);
      const groups = await Promise.all(documents.map(async (d) => (await api.fields(d.id)).map((field) => ({ ...field, documentId: d.id }))));
      return groups.flat().filter((f) => pending.finding.field_ids.includes(f.id));
    },
    enabled: decision === "correct", staleTime: 0,
  });
  const accessRefusal = useAccessRefusal(["review-fields", projectId, pending.finding.id, pending.finding.version], fields.error);
  const field = accessRefusal ? undefined : fields.data?.find((f) => f.id === fieldId);
  const expectedSeq = correctionFieldSeq(pending, fieldId);
  const correctionProblem = expectedSeq === undefined ? text.correctionSnapshotUnavailable : field && field.review_seq !== expectedSeq ? text.correctionSnapshotChanged : null;
  const correctionBlocked = !field || fields.isFetching || fields.isError || !!correctionProblem;
  return <section className="review-pending" aria-label={text.pending}>
    <h3 ref={heading} tabIndex={-1}>{text.pending}</h3>
    <FindingSummary finding={{ ...pending.finding, evidence: pending.evidence, affected_field_ids: pending.finding.field_ids }} />
    {pending.model_suggestion && <ReviewSuggestion suggestion={pending.model_suggestion} />}
    {!pending.finding.field_ids.length && <p className="small muted">{text.noCorrection}</p>}
    <form ref={form} tabIndex={-1} aria-label={text.pending} className="form-stack" onSubmit={(event) => {
      event.preventDefault();
      if (busy || (decision === "correct" && correctionBlocked)) return;
      const data = new FormData(event.currentTarget);
      try {
        const input = sessionDecision(pending, decision, String(data.get("comment") ?? ""), decision === "correct" ? { fieldId, value: correctionValue(data) } : undefined, t);
        setError(undefined);
        submit(input, decision === "correct" && field ? { documentId: field.documentId, reviewSeq: field.review_seq } : undefined);
      } catch (error) { setError(error instanceof Error ? error : new Error(String(error))); }
    }}>
      <fieldset disabled={busy}>
        <label>{text.decision}<select id="review-decision" name="review-decision" value={decision ?? ""} onChange={(event) => { setDecision(event.target.value as ReviewDecision); setError(undefined); }}>
          {options.map((option) => <option key={option} value={option}>{text.decisions[option]}</option>)}
        </select></label>
        {decision === "correct" && <>
          <label>{text.field}<select id="review-field" name="review-field" value={fieldId} onChange={(event) => { setFieldId(event.target.value); setError(undefined); }}>
            {pending.finding.field_ids.map((id) => {
              const candidate = accessRefusal ? undefined : fields.data?.find((f) => f.id === id);
              return <option key={id} value={id}>{candidate ? (enumLabel(t.fields, candidate.field_name, t.ui.unknownField)) : id}</option>;
            })}
          </select></label>
          {(accessRefusal || fields.isError) && <>
            {field && <p role="status">{t.analyzer.fieldsRefreshUncertain}</p>}
            <ErrorState error={accessRefusal ?? fields.error} retry={() => {
              // The retry control disappears after success; keep keyboard focus
              // on the retained form before starting the read.
              form.current?.focus();
              void fields.refetch();
            }} />
          </>}
          {accessRefusal ? null : correctionProblem ? <p role="alert" className="error">{correctionProblem}</p> : fields.isPending ? <Loading /> : field ? <FieldValueInputs key={`${field.id}:${field.review_seq}`} type={field.value_type} value={field.current_value} /> : !fields.isError && <p role="alert" className="error">{text.invalidCorrection}</p>}
          <p className="small muted">{text.correctionNote}</p>
        </>}
        <label>{text.comment}<textarea name="comment" maxLength={2000} rows={3} /></label>
        {error && <p role="alert" className="error">{error.message}</p>}
        <Button type="submit" disabled={!options.length || (decision === "correct" && correctionBlocked)}>{busy ? text.saving : text.save}</Button>
      </fieldset>
    </form>
  </section>;
}

function SessionController({ projectId, sessionId }: { projectId: string; sessionId: string }) {
  const { t, locale } = useI18n();
  const text = t.reviewSession;
  const router = useRouter();
  const client = useQueryClient();
  const [restore, setRestore] = useState("");
  const [accessError, setAccessError] = useState<unknown>(null);
  // One action owns both its request and reconciliation, including the event
  // batch before React renders disabled controls.
  const section = useRef<HTMLElement>(null);
  const sending = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const queryKey = ["review-session", projectId, sessionId];
  // One idempotency key per user click; kept across failed retries, dropped on success.
  const startKey = useRef<string | null>(null);
  const query = useQuery({
    queryKey, queryFn: async () => {
      try {
        const session = await api.reviewSession(sessionId);
        setAccessError(null);
        return session;
      } catch (error) {
        if (sessionAccessRefused(error)) setAccessError(error);
        throw error;
      }
    }, enabled: !!sessionId,
    staleTime: 0, refetchOnWindowFocus: false, retry: false,
    refetchIntervalInBackground: true,
    refetchInterval: (q) => {
      // Stateless backoff keyed on completed fetches, so repeated evaluations do not skip steps.
      if (accessError || sessionAccessRefused(q.state.error) || q.state.data?.status !== "starting") return false;
      return startingPollDelay(Math.max(0, q.state.dataUpdateCount - 1));
    },
  });
  const invalidateProject = async () => {
    // Refresh failures must not turn an accepted decision into a failed POST
    // or overwrite its receipt with a reconciliation read.
    await Promise.allSettled([
      client.invalidateQueries({ queryKey: ["findings", projectId] }),
      client.invalidateQueries({ queryKey: ["fields"] }),
      client.invalidateQueries({ queryKey: ["finding"] }),
      client.invalidateQueries({ queryKey: ["review-fields", projectId] }),
    ]);
  };
  const start = useMutation({
    mutationFn: () => api.startReview(projectId, (startKey.current ??= crypto.randomUUID())), retry: false,
    onSuccess: async (session) => {
      startKey.current = null;
      client.setQueryData(["review-session", projectId, session.session_id], session);
      if (mounted.current) router.push(sessionHref(projectId, session.session_id));
      await invalidateProject();
    },
    onError: invalidateProject,
    onSettled: () => { sending.current = false; },
  });
  const resume = useMutation({
    mutationFn: ({ input, snapshot }: { input: SessionDecisionInput; snapshot?: CorrectionSnapshot }) => resumeReviewedSession(projectId, sessionId, input, snapshot, t), retry: false,
    onSuccess: async (session) => { client.setQueryData(queryKey, session); await invalidateProject(); },
    // A resume can advance the graph even when it returns 409/422 or loses its response.
    // Always inspect checkpoint/history before allowing another manual decision.
    onError: async () => { await Promise.allSettled([query.refetch(), invalidateProject()]); },
    onSettled: () => { sending.current = false; },
  });
  const recover = useMutation({
    mutationFn: () => api.recoverReview(sessionId), retry: false,
    onSuccess: async (session) => { client.setQueryData(queryKey, session); await invalidateProject(); },
    onError: async () => { await Promise.allSettled([query.refetch(), invalidateProject()]); },
    onSettled: () => { sending.current = false; },
  });
  const wrongProject = query.data && query.data.project_id !== projectId;
  // A definitive refusal invalidates visibility of the cached checkpoint,
  // including its history/report and recovery actions. Transient failures still
  // retain mounted drafts; only a successful read restores refused content.
  const accessRefused = !!accessError || sessionAccessRefused(query.error);
  const active = (query.data?.status === "pending_decision" && !wrongProject) || start.data?.status === "pending_decision";
  const busy = start.isPending || resume.isPending || recover.isPending || query.isFetching;
  const decisionBlocked = busy || query.isError;
  const startBlocked = busy || !!active || query.data?.status === "starting" || start.data?.status === "starting" || (!!sessionId && (!query.data || query.isError));
  const linkedSessionId = sessionId || start.data?.session_id;
  return <section ref={section} tabIndex={-1} className="panel review-session" aria-label={text.title} aria-busy={busy}>
    <h2>{text.title}</h2><p>{text.description}</p><p className="small muted">{USE_MOCKS ? text.mockNote : text.startNote}</p>
    <div className="validation-actions">
      <Button onClick={() => {
        if (sending.current || startBlocked) return;
        sending.current = true;
        start.mutate();
      }} disabled={startBlocked}>{start.isPending ? text.starting : text.start}</Button>
      {sessionId && <Button variant="outline" disabled={busy} onClick={() => query.refetch()}>{text.refresh}</Button>}
      {linkedSessionId && <Link className="text-link" href={sessionHref(projectId, linkedSessionId)}>{text.permalink}</Link>}
      {sessionId && <Link className="text-link" href={sessionHref(projectId)}>{text.clear}</Link>}
    </div>
    {(start.isPending || recover.isPending) && <SessionWait />}
    {!sessionId && <form className="review-restore" onSubmit={(event) => { event.preventDefault(); if (!sending.current && !busy && restore.trim()) router.push(sessionHref(projectId, restore.trim())); }}>
      <label>{text.sessionId}<input id="review-session-id" name="review-session-id" autoComplete="off" value={restore} onChange={(event) => setRestore(event.target.value)} required maxLength={120} /></label>
      <Button variant="outline" type="submit" disabled={busy || !restore.trim()}>{text.open}</Button>
    </form>}
    <ApiProblem error={start.error} />
    {(reviewRoutesUnavailable(start.error) || reviewRoutesUnavailable(query.error)) && <p className="error" role="alert">{text.unavailable}</p>}
    {sessionId && query.isError && <>
      {query.data && !wrongProject && !accessRefused && <p role="status">{text.refreshUncertain}</p>}
      <ErrorState error={query.error} retry={() => {
        section.current?.focus();
        void query.refetch();
      }} />
    </>}
    {sessionId && !accessRefused && (query.isPending ? <Loading /> : wrongProject ? <p role="alert" className="error">{text.wrongProject}</p> : query.data && <>
      <p className="small muted">{text.sessionId}: <code>{query.data.session_id}</code></p>
      <ReviewSessionSummary session={query.data} />
      {(query.data.status === "stalled" || query.data.status === "failed") && query.data.resumable === true && <Button disabled={decisionBlocked} onClick={() => {
        if (sending.current || decisionBlocked || wrongProject) return;
        sending.current = true;
        recover.mutate();
      }}>{recover.isPending ? (locale === "kk" ? "Қалпына келтірілуде…" : "Восстановление…") : (locale === "kk" ? "Сессияны қалпына келтіру" : "Восстановить сессию")}</Button>}
      <ApiProblem error={recover.error} />
      <ApiProblem error={resume.error} />
      {resume.error && <p role="alert">{text.reloadError}</p>}
      {query.data.pending && query.data.status === "pending_decision" && <ReviewDecisionForm
        key={`${query.data.pending.finding.id}:${query.data.pending.finding.version}:${JSON.stringify(query.data.pending.finding.field_seqs)}:${query.data.history.length}`}
        pending={query.data.pending} projectId={projectId} busy={decisionBlocked} submit={(input, snapshot) => {
          if (sending.current || decisionBlocked || !active) return;
          sending.current = true;
          resume.mutate({ input, snapshot });
        }}
      />}
    </>)}
  </section>;
}

export function ReviewSessionsPage() {
  const { t } = useI18n();
  const text = t.reviewSession;
  const workspace = useWorkspace();
  const params = useSearchParams();
  const router = useRouter();
  const projectId = params.get("project") ?? workspace.projectId;
  const sessionId = params.get("session") ?? "";
  const project = workspace.projects.find((p) => p.id === projectId);
  const selectProject = workspace.setProjectId;
  useEffect(() => { if (project) selectProject(project.id); }, [project, selectProject]);
  return <>
    <PageHeading title={text.title} description={text.description} action={workspace.projects.length ? <label className="inline-label">{t.common.project}<select id="review-project" name="review-project" value={projectId} onChange={(event) => { workspace.setProjectId(event.target.value); router.push(sessionHref(event.target.value)); }}>{workspace.projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label> : undefined} />
    <p><Link className="text-link" href="/validation">{t.validation.title}</Link>{project ? ` · ${project.name}` : ""}</p>
    {workspace.isPending ? <Loading /> : workspace.isError ? <ErrorState retry={workspace.refetch} /> : !project ? <Empty title={t.common.noProject} /> : <SessionController key={`${projectId}:${sessionId}`} projectId={projectId} sessionId={sessionId} />}
  </>;
}
