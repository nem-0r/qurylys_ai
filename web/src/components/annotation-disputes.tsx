"use client";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { annotationApi } from "@/lib/api/annotation";
import type { AdjudicationCreate, AnnotationEvidence, Dispute, LabelFlag, LabelOut, TaskDetail } from "@/lib/api/annotation-types";
import { loadAdjudicatorName, pointsEvidence, saveAdjudicatorName } from "@/lib/annotation";
import { annotationCopy, fieldLabel, type AnnotationCopy } from "@/lib/annotation-copy";
import { AnnotationProblem } from "./annotation-problem";
import { Empty, ErrorState, Loading } from "./feedback";
import { useI18n } from "./i18n-provider";
import { Button } from "./ui/button";
import { useAccessRefusal } from "./use-access-refusal";

const FLAG_KEY: Record<LabelFlag, keyof AnnotationCopy> = { value: "flagValue", not_present: "flagNotPresent", ambiguous: "flagAmbiguous" };

export function AnnotationDisputes({ task, readBlocked = false }: { task: TaskDetail; readBlocked?: boolean }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const disputes = useQuery({ queryKey: ["annotation-disputes", task.id], queryFn: () => annotationApi.disputes(task.id) });
  const refusal = useAccessRefusal(["annotation-disputes", task.id], disputes.error);
  const [name, setName] = useState(() => (typeof window === "undefined" ? "" : loadAdjudicatorName()));
  const filenames = new Map(task.documents.map((d) => [d.document_id, d.filename]));
  return (
    <section className="panel" aria-labelledby="ann-disputes-title">
      <div className="panel-toolbar">
        <h2 id="ann-disputes-title">{copy.disputesTitle}</h2>
        <Button variant="ghost" disabled={disputes.isFetching} onClick={() => disputes.refetch()}>{copy.refresh}</Button>
      </div>
      <label className="ann-name">{copy.adjudicatorName}
        <input name="adjudicator" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
        <span className="muted">{copy.adjudicatorHint}</span>
      </label>
      {disputes.isError && disputes.data && !refusal && <p className="notice" role="status">{copy.disputesRefreshFailed}</p>}
      {disputes.isPending ? <Loading /> : refusal || !disputes.data ? <ErrorState error={refusal ?? disputes.error} retry={disputes.refetch} /> : !disputes.data.length ? <Empty title={copy.noDisputes} /> : (
        <ul className="ann-disputes">
          {disputes.data.map((d) => (
            <li key={`${task.id}|${d.unit.document_id}|${d.unit.field_name}|${d.unit.line_key}`}>
              <DisputeCard taskId={task.id} dispute={d} filename={filenames.get(d.unit.document_id) ?? d.unit.document_id} adjudicator={name} readBlocked={readBlocked || disputes.isError} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function LabelColumn({ title, label }: { title: string; label: LabelOut | null }) {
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
          {label.evidence && <div><dt>{copy.evidence}</dt><dd>{copy.evidencePage} {label.evidence.page_no}{label.evidence.bbox ? ` · ${copy.evidenceBbox}` : ""}{label.evidence.text ? <> · <q>{label.evidence.text}</q></> : null}</dd></div>}
        </dl>
      )}
    </div>
  );
}

export function DisputeCard({ taskId, dispute, filename, adjudicator, readBlocked = false }: { taskId: string; dispute: Dispute; filename: string; adjudicator: string; readBlocked?: boolean }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const client = useQueryClient();
  const [flag, setFlag] = useState<LabelFlag>("value");
  const [raw, setRaw] = useState("");
  const [rationale, setRationale] = useState("");
  const [evidence, setEvidence] = useState<AnnotationEvidence | null>(null);
  const [error, setError] = useState<string>();
  const sending = useRef(false);
  const [confirmed, setConfirmed] = useState(false);
  const take = (label: LabelOut | null) => {
    if (!label) return;
    setFlag(label.flag);
    setRaw(label.flag === "value" ? (label.raw_value ?? "") : "");
    setEvidence(label.evidence ?? null);
  };
  const mutation = useMutation({
    mutationFn: (input: AdjudicationCreate) => annotationApi.adjudicate(taskId, input),
    onSuccess: async (_result, input) => {
      setConfirmed(true);
      saveAdjudicatorName(input.annotator);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["annotation-disputes", taskId] }),
        client.invalidateQueries({ queryKey: ["annotation-task", taskId] }),
        client.invalidateQueries({ queryKey: ["annotation-agreement", taskId] }),
      ]);
    },
    onSettled: () => { sending.current = false; },
    retry: false,
  });
  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (sending.current || readBlocked || confirmed) return;
    if (!adjudicator.trim()) return setError(copy.adjudicatorRequired);
    if (flag === "value" && !raw.trim()) return setError(copy.valueRequired);
    // The backend also enforces this; failing fast keeps the reviewer on the form.
    if (!rationale.trim()) return setError(copy.rationaleRequired);
    setError(undefined);
    sending.current = true;
    mutation.mutate({
      annotator: adjudicator.trim(), unit: dispute.unit, flag,
      raw_value: flag === "value" ? raw.trim() : null, rationale: rationale.trim(),
      evidence: evidence ? pointsEvidence(evidence.page_no, evidence.bbox, evidence.text) : null,
    });
  }
  const { unit } = dispute;
  return (
    <form className="ann-dispute" noValidate onSubmit={submit} aria-label={`${filename} · ${fieldLabel(copy, unit.field_name)}`}>
      <h3>{fieldLabel(copy, unit.field_name)}{unit.line_key ? <code> {unit.line_key}</code> : null} <span className="muted">· {filename}</span></h3>
      <div className="ann-sides">
        <LabelColumn title={copy.disputeA} label={dispute.a} />
        <LabelColumn title={copy.disputeB} label={dispute.b} />
      </div>
      {confirmed && <p className="notice" role="status">{copy.adjudicationSaved}</p>}
      <fieldset className="ann-fields" disabled={mutation.isPending || confirmed} aria-busy={mutation.isPending}>
        <legend className="sr-only">{copy.adjudicate}</legend>
        <div className="ann-grid">
          <label>{copy.flag}
            <select name="flag" value={flag} onChange={(e) => { setFlag(e.target.value as LabelFlag); setEvidence(null); }}>
              {(["value", "not_present", "ambiguous"] as const).map((f) => <option key={f} value={f}>{copy[FLAG_KEY[f]]}</option>)}
            </select>
          </label>
          <label>{copy.valueLabel}
            <input name="raw" value={raw} disabled={flag !== "value"} onChange={(e) => { setRaw(e.target.value); setEvidence(null); }} />
          </label>
        </div>
        <div className="ann-actions">
          <Button type="button" size="sm" variant="outline" disabled={!dispute.a} onClick={() => take(dispute.a)}>{copy.takeA}</Button>
          <Button type="button" size="sm" variant="outline" disabled={!dispute.b} onClick={() => take(dispute.b)}>{copy.takeB}</Button>
        </div>
        <p className="ann-chip muted" role="status">{copy.evidence}: {evidence ? `${copy.evidencePage} ${evidence.page_no}${evidence.bbox ? ` · ${copy.evidenceBbox}` : ""}` : copy.evidenceNone}</p>
        <label>{copy.rationale} <span className="muted">({copy.required})</span>
          <textarea name="rationale" rows={3} value={rationale} required aria-required="true" aria-invalid={!!error && !rationale.trim()} onChange={(e) => setRationale(e.target.value)} maxLength={4000} />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <AnnotationProblem error={mutation.error} />
        <div className="ann-actions"><Button type="submit" disabled={mutation.isPending || readBlocked || confirmed}>{copy.adjudicate}</Button></div>
      </fieldset>
    </form>
  );
}
