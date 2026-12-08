"use client";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/client";
import { annotationApi, uncertainAnnotationWrite } from "@/lib/api/annotation";
import { invalidateAnnotationPublication } from "@/lib/annotation-cache";
import type { AdjudicationCreate, AnnotationEvidence, Dispute, LabelFlag, LabelOut, TaskDetail } from "@/lib/api/annotation-types";
import { labelErrorsOf, loadAdjudicatorName, pointsEvidence, saveAdjudicatorName, unitKey, type UnitError } from "@/lib/annotation";
import { annotationCopy, fieldLabel, labelErrorText, type AnnotationCopy } from "@/lib/annotation-copy";
import { AnnotationProblem, problemSlug } from "./annotation-problem";
import { Empty, ErrorState, Loading } from "./feedback";
import { useI18n } from "./i18n-provider";
import { PdfViewer } from "./pdf-viewer";
import { useDocumentSource } from "./use-document-source";
import { Button } from "./ui/button";
import { useAccessRefusal } from "./use-access-refusal";

import { useUnsavedDeparture } from "./use-unsaved-departure";

const FLAG_KEY: Record<LabelFlag, keyof AnnotationCopy> = { value: "flagValue", not_present: "flagNotPresent", ambiguous: "flagAmbiguous" };

const disputeKey = (taskId: string, dispute: Dispute) => JSON.stringify([
  taskId, dispute.unit.document_id, dispute.unit.field_name, dispute.unit.line_key,
]);

export function AnnotationDisputes({ task, readBlocked = false }: { task: TaskDetail; readBlocked?: boolean }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const disputes = useQuery({ queryKey: ["annotation-disputes", task.id], queryFn: () => annotationApi.disputes(task.id) });
  const refusal = useAccessRefusal(["annotation-disputes", task.id], disputes.error);
  const [name, setName] = useState(() => (typeof window === "undefined" ? "" : loadAdjudicatorName()));
  const nameInput = useRef<HTMLInputElement>(null);
  const [nameRequired, setNameRequired] = useState(false);
  const nameErrorId = useId();
  const focusName = useCallback(() => {
    setNameRequired(true);
    nameInput.current?.focus();
  }, []);
  // Keep the source pair for each mounted dirty card. A successful queue
  // refresh can remove a unit after another arbiter resolves it; the local
  // draft must survive that removal until the user explicitly discards it.
  const [dirtyCards, setDirtyCards] = useState<Map<string, Dispute>>(() => new Map());
  const reportDirty = useCallback((key: string, dirty: boolean, dispute?: Dispute) => {
    setDirtyCards((current) => {
      if (dirty ? current.get(key) === dispute : !current.has(key)) return current;
      const next = new Map(current);
      if (dirty && dispute) next.set(key, dispute); else next.delete(key);
      return next;
    });
  }, []);
  // One guard for the entire queue, including hidden task panels.
  useUnsavedDeparture(dirtyCards.size > 0, copy.leaveUnsaved);
  const filenames = new Map(task.documents.map((d) => [d.document_id, d.filename]));
  const currentKeys = new Set(disputes.data?.map((d) => disputeKey(task.id, d)));
  const withdrawn = [...dirtyCards].filter(([key]) => !currentKeys.has(key)).map(([, dispute]) => dispute);
  const visible = [...(disputes.data ?? []), ...withdrawn];
  return (
    <section className="panel" aria-labelledby="ann-disputes-title">
      <div className="panel-toolbar">
        <h2 id="ann-disputes-title">{copy.disputesTitle}</h2>
        <Button variant="ghost" disabled={disputes.isFetching} onClick={() => disputes.refetch()}>{copy.refresh}</Button>
      </div>
      <label className="ann-name">{copy.adjudicatorName}
        <input ref={nameInput} name="adjudicator" value={name} aria-invalid={nameRequired} aria-describedby={nameRequired ? nameErrorId : undefined} onChange={(e) => { setName(e.target.value); setNameRequired(false); }} maxLength={200} />
        <span className="muted">{copy.adjudicatorHint}</span>
      </label>
      {nameRequired && <p id={nameErrorId} className="error" role="alert">{copy.adjudicatorRequired}</p>}
      {disputes.isError && disputes.data && !refusal && <p className="notice" role="status">{copy.disputesRefreshFailed}</p>}
      {disputes.isPending ? <Loading /> : refusal || !disputes.data ? <ErrorState error={refusal ?? disputes.error} retry={disputes.refetch} /> : !visible.length ? <Empty title={copy.noDisputes} /> : (
        <ul className="ann-disputes">
          {visible.map((d) => (
            <li key={disputeKey(task.id, d)}>
              <DisputeCard taskId={task.id} dispute={d} filename={filenames.get(d.unit.document_id) ?? d.unit.document_id} adjudicator={name} onDirtyChange={reportDirty} onNameRequired={focusName} withdrawn={!currentKeys.has(disputeKey(task.id, d))}
                onDiscard={() => {
                  if (window.confirm(copy.discardDisputeConfirm)) reportDirty(disputeKey(task.id, d), false);
                }} readBlocked={readBlocked || disputes.isError} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function LabelColumn({ title, label, onSource }: { title: string; label: LabelOut | null; onSource: (evidence: AnnotationEvidence) => void }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  return (
    <div className="ann-side">
      <h4>{title}{label ? <span className="muted"> · {label.annotator}</span> : null}</h4>
      {!label ? <p className="muted">{copy.notLabelled}</p> : (
        <dl>
          <div><dt>{copy.flag}</dt><dd>{copy[FLAG_KEY[label.flag]]}</dd></div>
          {label.flag === "value" && <div><dt>{copy.valueLabel}</dt><dd><code>{label.raw_value}</code></dd></div>}
          {label.flag === "value" && <div><dt>{copy.canonical}</dt><dd><code>{label.canonical_value ?? "—"}</code></dd></div>}
          {label.comment && <div><dt>{copy.commentLabel}</dt><dd className="ann-comment-text">{label.comment}</dd></div>}
          {label.evidence && <div><dt>{copy.evidence}</dt><dd><Button type="button" size="sm" variant="outline" aria-label={`${title} · ${copy.evidenceGo} · ${copy.evidencePage} ${label.evidence.page_no}`} onClick={() => onSource(label.evidence!)}>{copy.evidenceGo}</Button> {copy.evidencePage} {label.evidence.page_no}{label.evidence.bbox ? ` · ${copy.evidenceBbox}` : ""}{label.evidence.text ? <> · <q>{label.evidence.text}</q></> : null}</dd></div>}
        </dl>
      )}
    </div>
  );
}

/** Lazy original-only preview: never read extracted fields or page-analysis data. */
function DisputeSource({ documentId, evidence, selectionKey }: { documentId: string; evidence: AnnotationEvidence; selectionKey: number }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const document = useQuery({ queryKey: ["document", documentId], queryFn: () => api.document(documentId) });
  const refusal = useAccessRefusal(["document", documentId], document.error);
  const original = useDocumentSource(refusal ? undefined : document.data);
  if (document.isPending) return <Loading />;
  if (refusal || !document.data) return <ErrorState error={refusal ?? document.error} retry={document.refetch} />;
  return <div aria-label={copy.evidence}>
    {document.isError && <p className="notice" role="status">{copy.documentRefreshFailed}</p>}
    {original.source?.url ? <PdfViewer fileUrl={original.source.url} sourcePage={evidence.page_no} sourceBbox={evidence.bbox ?? undefined} selectionKey={selectionKey} />
      : original.source?.error ? <div role="alert"><p>{copy.pdfFailed}</p><Button type="button" variant="outline" onClick={original.retry}>{copy.refresh}</Button></div>
      : <p role="status">{copy.loadingDocument}</p>}
  </div>;
}

export function DisputeCard({ taskId, dispute, filename, adjudicator, onDirtyChange, onNameRequired, withdrawn = false, onDiscard, readBlocked = false }: { withdrawn?: boolean; onDiscard?: () => void; onNameRequired?: () => void; onDirtyChange?: (key: string, dirty: boolean, dispute?: Dispute) => void; taskId: string; dispute: Dispute; filename: string; adjudicator: string; readBlocked?: boolean }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const client = useQueryClient();
  const [flag, setFlag] = useState<LabelFlag>("value");
  const [raw, setRaw] = useState("");
  const [rationale, setRationale] = useState("");
  const [evidence, setEvidence] = useState<AnnotationEvidence | null>(null);
  const [error, setError] = useState<"adjudicator" | "value" | "rationale">();
  const errorId = useId();
  const [valueError, setValueError] = useState<UnitError>();
  const valueErrorId = useId();
  const rawInput = useRef<HTMLInputElement>(null);
  const rationaleInput = useRef<HTMLTextAreaElement>(null);
  // A required-field error describes the current decision, including values
  // adopted from A/B and absence flags. Keep unrelated errors until corrected.
  const missingValue = error === "value" && flag === "value" && !raw.trim();
  const missingRationale = error === "rationale" && !rationale.trim();
  const errorText = error === "adjudicator" && !adjudicator.trim() ? copy.adjudicatorRequired
    : missingValue ? copy.valueRequired : missingRationale ? copy.rationaleRequired : undefined;
  const sending = useRef(false);
  const [confirmed, setConfirmed] = useState(false);
  const [outcomeUnknown, setOutcomeUnknown] = useState(false);
  const draftKey = disputeKey(taskId, dispute);
  const dirty = !confirmed && (flag !== "value" || raw !== "" || rationale !== "" || evidence !== null);
  useEffect(() => { onDirtyChange?.(draftKey, dirty, dispute); }, [onDirtyChange, draftKey, dirty, dispute]);
  useEffect(() => () => { onDirtyChange?.(draftKey, false); }, [onDirtyChange, draftKey]);
  const [basisRejected, setBasisRejected] = useState(false);
  // Submitted labels are append-only: a new id means a different decision basis.
  const pairKey = JSON.stringify([taskId, dispute.unit.document_id, dispute.unit.field_name, dispute.unit.line_key, dispute.a?.id ?? null, dispute.b?.id ?? null]);
  const [reviewedPair, setReviewedPair] = useState(pairKey);
  const pairChanged = pairKey !== reviewedPair || basisRejected;
  const flagInput = useRef<HTMLSelectElement>(null);
  const [source, setSource] = useState<{ evidence: AnnotationEvidence; key: number }>();
  const showSource = (evidence: AnnotationEvidence) => setSource((current) => ({ evidence, key: (current?.key ?? 0) + 1 }));
  const take = (label: LabelOut | null) => {
    if (!label) return;
    setValueError(undefined);
    mutation.reset();
    setFlag(label.flag);
    setRaw(label.flag === "value" ? (label.raw_value ?? "") : "");
    setEvidence(label.evidence ?? null);
  };
  const mutation = useMutation({
    mutationFn: (input: AdjudicationCreate) => annotationApi.adjudicate(taskId, input),
    onSuccess: async (_result, input) => {
      setConfirmed(true);
      setOutcomeUnknown(false);
      saveAdjudicatorName(input.annotator);
      await invalidateAnnotationPublication(client, taskId);
    },
    onError: async (error) => {
      if (uncertainAnnotationWrite(error)) {
        // The decision may have committed before its response was lost. Refresh
        // live gold/progress, retaining the dirty card even if it leaves the
        // queue. Never infer success or automatically replay an adjudication.
        setOutcomeUnknown(true);
        await invalidateAnnotationPublication(client, taskId);
      }
      if (error instanceof ApiError && problemSlug(error) === "invalid-label") {
        const rejected = labelErrorsOf(error.problem)[unitKey(dispute.unit.field_name, dispute.unit.line_key)];
        // Evidence or task-schema failures need the general problem view;
        // only rejected printed values belong to this editable input.
        if (rejected && ["value-required", "invalid-value", "invalid-date", "invalid-amount", "invalid-currency", "invalid-deadline"].includes(rejected.code)) setValueError(rejected);
      }
      if (problemSlug(error) !== "adjudication-basis-changed") return;
      // Keep the rejected draft fenced even if the refresh fails or returns
      // the same pair. Only an explicit review can acknowledge a new basis.
      setBasisRejected(true);
      await client.invalidateQueries({ queryKey: ["annotation-disputes", taskId] });
    },
    onSettled: () => { sending.current = false; },
    retry: false,
  });
  useEffect(() => {
    // Mutation callbacks run before the disabled fieldset is unlocked.
    if (!mutation.isPending && valueError) rawInput.current?.focus();
  }, [mutation.isPending, valueError]);
  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (sending.current || readBlocked || withdrawn || confirmed || pairChanged) return;
    if (!adjudicator.trim()) {
      // The shared name input owns its error; do not leave stale copies
      // inside every card after the name has been corrected.
      setError(onNameRequired ? undefined : "adjudicator");
      onNameRequired?.();
      return;
    }
    if (flag === "value" && !raw.trim()) {
      setError("value");
      rawInput.current?.focus();
      return;
    }
    // The backend also enforces this; failing fast keeps the reviewer on the form.
    if (!rationale.trim()) {
      setError("rationale");
      rationaleInput.current?.focus();
      return;
    }
    setError(undefined);
    setValueError(undefined);
    sending.current = true;
    mutation.mutate({
      annotator: adjudicator.trim(), unit: dispute.unit, flag,
      expected_basis: { a_id: dispute.a?.id ?? null, b_id: dispute.b?.id ?? null, adjudication_id: null },
      raw_value: flag === "value" ? raw.trim() : null, rationale: rationale.trim(),
      evidence: evidence ? pointsEvidence(evidence.page_no, evidence.bbox, evidence.text) : null,
    });
  }
  const { unit } = dispute;
  return (
    <div className="ann-dispute" aria-label={`${filename} · ${fieldLabel(copy, unit.field_name)}`}>
      <h3>{fieldLabel(copy, unit.field_name)}{unit.line_key ? <code> {unit.line_key}</code> : null} <span className="muted">· {filename}</span></h3>
      <div className="ann-sides">
        <LabelColumn title={copy.disputeA} label={dispute.a} onSource={showSource} />
        <LabelColumn title={copy.disputeB} label={dispute.b} onSource={showSource} />
      </div>
      {source && <DisputeSource key={unit.document_id} documentId={unit.document_id} evidence={source.evidence} selectionKey={source.key} />}
      {confirmed && <p className="notice" role="status">{copy.adjudicationSaved}</p>}
      {outcomeUnknown && <p className="notice" role="status" data-adjudication-uncertain>{copy.adjudicationOutcomeUnknown}</p>}
      {withdrawn && <div className="notice" data-dispute-withdrawn>
        <p role="status">{copy.disputeWithdrawn}</p>
        <Button type="button" variant="outline" data-discard-dispute disabled={mutation.isPending} onClick={onDiscard}>{copy.discardDisputeDraft}</Button>
      </div>}
      {/* The PDF page navigator owns a form; keep adjudication as its sibling. */}
      <form noValidate onSubmit={submit} aria-label={`${filename} · ${fieldLabel(copy, unit.field_name)}`}>
        {pairChanged && !confirmed && !withdrawn && <div className="notice" data-dispute-changed>
          <p role="status">{copy.disputeChanged}</p>
          <Button type="button" variant="outline" data-review-dispute disabled={mutation.isPending || readBlocked} onClick={() => {
            if (sending.current || readBlocked || confirmed) return;
            setReviewedPair(pairKey);
            setBasisRejected(false);
            setFlag("value");
            setRaw("");
            setEvidence(null);
            setSource(undefined);
            setError(undefined);
            setValueError(undefined);
            mutation.reset();
            flagInput.current?.focus();
          }}>{copy.reviewChangedDispute}</Button>
        </div>}
        <fieldset className="ann-fields" disabled={mutation.isPending || confirmed || withdrawn} aria-busy={mutation.isPending}>
          <legend className="sr-only">{copy.adjudicate}</legend>
          <div className="ann-grid">
            <label>{copy.flag}
              <select ref={flagInput} name="flag" value={flag} onChange={(e) => { setFlag(e.target.value as LabelFlag); setEvidence(null); setValueError(undefined); mutation.reset(); }}>
                {(["value", "not_present", "ambiguous"] as const).map((f) => <option key={f} value={f}>{copy[FLAG_KEY[f]]}</option>)}
              </select>
            </label>
            <label>{copy.valueLabel}
              <input ref={rawInput} name="raw" value={raw} disabled={flag !== "value"} aria-invalid={!!valueError || missingValue} aria-describedby={valueError ? valueErrorId : missingValue ? errorId : undefined} onChange={(e) => { setRaw(e.target.value); setEvidence(null); setValueError(undefined); mutation.reset(); }} />
            </label>
          </div>
          <div className="ann-actions">
            <Button type="button" size="sm" variant="outline" disabled={!dispute.a} onClick={() => take(dispute.a)}>{copy.takeA}</Button>
            <Button type="button" size="sm" variant="outline" disabled={!dispute.b} onClick={() => take(dispute.b)}>{copy.takeB}</Button>
          </div>
          <p className="ann-chip muted" role="status">{copy.evidence}: {evidence ? `${copy.evidencePage} ${evidence.page_no}${evidence.bbox ? ` · ${copy.evidenceBbox}` : ""}` : copy.evidenceNone}</p>
          <label>{copy.rationale} <span className="muted">({copy.required})</span>
            <textarea ref={rationaleInput} name="rationale" rows={3} value={rationale} required aria-required="true" aria-invalid={missingRationale} aria-describedby={missingRationale ? errorId : undefined} onChange={(e) => setRationale(e.target.value)} maxLength={4000} />
          </label>
          {errorText && <p id={errorId} className="error" role="alert">{errorText}</p>}
          {valueError && <p id={valueErrorId} className="error" role="alert" data-error-code={valueError.code}>{labelErrorText(copy, valueError.code)}</p>}
          {!(problemSlug(mutation.error) === "invalid-label" && valueError) && <AnnotationProblem error={mutation.error} />}
          <div className="ann-actions"><Button type="submit" disabled={mutation.isPending || readBlocked || withdrawn || confirmed || pairChanged}>{copy.adjudicate}</Button></div>
        </fieldset>
      </form>
    </div>
  );
}
