"use client";
import { formatNumber } from "@/lib/number-format";
import { DisplayDate } from "./display-date";
import { useI18n } from "./i18n-provider";
import { enumLabel } from "@/lib/enum-label";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight } from "lucide-react";
import { api, ApiError } from "@/lib/api/client";
import type { Finding, FindingUserStatus } from "@/lib/api/types";
import { formatAmount, formatDecimal } from "@/lib/decimal";
import { findingCopy, findingVariantLabel, type FindingCopyInput } from "@/lib/finding-copy";
import { findingActionKey, findingSources, findingTransitions, validationActionKey } from "@/lib/validation";
import { ApiProblem } from "./api-problem";
import { ErrorState, Loading } from "./feedback";
import { FINDING_TONES, statusTone } from "@/lib/status";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogTrigger } from "./ui/dialog";

function FindingExplanation({ finding }: { finding: FindingCopyInput }) {
  const { locale } = useI18n();
  const copy = findingCopy(finding, locale);
  const variants = Array.isArray(finding.details?.variants) ? finding.details.variants : [];
  return <>
    {!copy.known && <p className="small muted">{copy.sourceLabel}</p>}
    <p>{copy.text}</p>
    {!!copy.facts.length && <ul className="small">{copy.facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul>}
    {!!variants.length && <details><summary>{locale === "kk" ? "Ведомость нұсқалары" : "Варианты ведомости"}</summary><ul className="small">{variants.map((variant, index) => {
      if (!variant || typeof variant !== "object") return null;
      const record = variant as Record<string, unknown>;
      if (typeof record.label !== "string" || typeof record.value !== "string") return null;
      const label = findingVariantLabel(record.label, locale);
      return <li key={index}>{label ?? `${copy.sourceLabel}: ${record.label}`} — {formatAmount(record.value)}{record.matched === true ? (locale === "kk" ? " · сәйкес келеді" : " · совпадает") : ""}</li>;
    })}</ul></details>}
    {copy.known && <details><summary>{copy.sourceLabel}</summary><p>{finding.explanation}</p></details>}
  </>;
}

export function FindingSummary({ finding }: { finding: Pick<Finding, "evidence" | "document_id" | "affected_field_ids" | "severity" | "status" | "explanation" | "affected_fields" | "affected_lines" | "expected" | "actual" | "rule_id"> & { provenance?: string; details?: Finding["details"]; category?: string } }) {
  const { t } = useI18n();
  const number = finding.details?.field === "quantity" ? formatDecimal : formatAmount;
  const sources = findingSources(finding, t);
  return <>
    <div className="finding-top">
      <Badge tone={finding.severity === "error" ? "danger" : finding.severity === "warning" ? "warning" : finding.severity === "info" ? "info" : "neutral"}>
        {enumLabel(t.validation.severity, finding.severity, t.ui.unknownCategory)}
      </Badge>
      <Badge tone={statusTone(FINDING_TONES, finding.status)}>{enumLabel(t.validation.statuses, finding.status, t.ui.unknownStatus)}</Badge>
    </div>
    <FindingExplanation finding={finding} />
    <dl>
      <div><dt>{t.validation.affected}</dt><dd>{finding.affected_fields.map((field) => enumLabel(t.fields, field, t.ui.unknownField)).join(", ") || t.validation.noFields}</dd></div>
      {/* API indices are zero-based, matching BoqLine.row_index. */}
      {!!finding.affected_lines.length && <div><dt>{t.validation.lines}</dt><dd>{finding.affected_lines.map((index) => formatNumber(index + 1)).join(", ")}</dd></div>}
      {finding.expected !== null && <div><dt>{t.validation.expected}</dt><dd>{number(finding.expected)}</dd></div>}
      {finding.actual !== null && <div><dt>{t.validation.actual}</dt><dd>{number(finding.actual)}</dd></div>}
      <div><dt>{t.validation.provenance}</dt><dd><code>{finding.provenance ? `${enumLabel(t.enums.provenance, finding.provenance, t.ui.unknownMethod)} · ` : ""}{finding.rule_id}</code></dd></div>
    </dl>
    <div className="finding-sources">
      {sources.length ? sources.map((source) => <Link key={source.href} href={source.href} className="text-link">{source.label}<ArrowUpRight size={14} aria-hidden="true" /></Link>) : <span className="small muted">{t.validation.noSource}</span>}
    </div>
  </>;
}

export function FindingHistory({ finding }: { finding: Finding }) {
  const { t } = useI18n();
  return <details className="finding-history">
    <summary>{t.validation.history} ({formatNumber(finding.events?.length ?? 0)})</summary>
    {finding.events?.length ? <ol>{finding.events.map((event) => <li key={event.seq}>
      <span>{event.from_status ? `${enumLabel(t.validation.statuses, event.from_status, t.ui.unknownStatus)} → ` : ""}{enumLabel(t.validation.statuses, event.to_status, t.ui.unknownStatus)}</span>
      <div className="small muted"><DisplayDate value={event.created_at} /> · {event.actor}</div>
      {event.comment && <p>{event.comment}</p>}
    </li>)}</ol> : <p className="small muted">{t.validation.noHistory}</p>}
  </details>;
}

function FindingReview({ id, projectId, close, onSaving }: { id: string; projectId: string; close: () => void; onSaving: (saving: boolean) => void }) {
  const { t } = useI18n();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["finding", id], queryFn: () => api.finding(id), staleTime: 0 });
  const [status, setStatus] = useState<FindingUserStatus>("confirmed");
  const [comment, setComment] = useState("");
  const formRef = useRef<HTMLFormElement>(null);
  // A draft belongs to the version first displayed, even when a background read
  // replaces the query data. Only an explicit new decision can adopt that version.
  const [draftVersion, setDraftVersion] = useState(query.data?.version);
  if (draftVersion === undefined && query.data) setDraftVersion(query.data.version);
  const mounted = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const busy = useIsMutating({ mutationKey: validationActionKey(projectId) }) > 0;
  const mutation = useMutation({
    mutationKey: findingActionKey(projectId, id),
    retry: false,
    mutationFn: ({ version, target }: { version: number; target: FindingUserStatus }) => api.updateFinding(id, { status: target, expected_version: version, comment: comment.trim() || null }),
    onSuccess: async (receipt) => {
      await client.cancelQueries({ queryKey: ["finding", id], exact: true });
      client.setQueryData(["finding", id], receipt);
      // A successful PATCH stays successful if a subsequent list read fails.
      await client.invalidateQueries({ queryKey: ["findings", projectId] }).catch(() => {});
      if (mounted.current) close();
    },
    onError: async () => {
      // A network/5xx failure can happen after commit just like a version conflict.
      await Promise.all([
        client.invalidateQueries({ queryKey: ["finding", id], exact: true }).catch(() => {}),
        client.invalidateQueries({ queryKey: ["findings", projectId] }).catch(() => {}),
      ]);
    },
    onSettled: () => { if (mounted.current) onSaving(false); },
  });
  if (query.isPending) return <Loading />;
  if (!query.data) return <ErrorState error={query.error} retry={query.refetch} />;
  const finding = query.data;
  const changed = draftVersion !== finding.version;
  const options = Object.hasOwn(findingTransitions, finding.status) ? findingTransitions[finding.status] : [];
  const target = options.includes(status) ? status : options[0];
  return <>
    <FindingExplanation finding={finding} />
    <p className="small muted"><Badge tone={statusTone(FINDING_TONES, finding.status)}>{enumLabel(t.validation.statuses, finding.status, t.ui.unknownStatus)}</Badge> · v{finding.version}</p>
    {query.isError && <>
      <p role="status">{t.validation.refreshUncertain}</p>
      <ErrorState error={query.error} retry={() => {
        // Retry disappears on success; keep keyboard position in the retained form.
        formRef.current?.focus();
        return query.refetch();
      }} />
    </>}
    <form ref={formRef} className="finding-review" tabIndex={-1} aria-label={t.validation.reviewTitle} aria-busy={mutation.isPending} onSubmit={(event) => {
      event.preventDefault();
      if (target && draftVersion !== undefined && !changed && !query.isError && !query.isFetching && !client.isMutating({ mutationKey: validationActionKey(projectId) })) {
        onSaving(true);
        mutation.mutate({ version: draftVersion, target });
      }
    }}>
      {changed && <div role="alert" className="small warning">
        <p>{t.validation.draftChanged}</p>
        <Button type="button" variant="outline" disabled={busy || query.isFetching || query.isError} onClick={(event) => {
          // This control disappears after reset; retain keyboard position in the form.
          event.currentTarget.form?.focus();
          setDraftVersion(finding.version);
          setStatus("confirmed");
          setComment("");
          mutation.reset();
        }}>{t.validation.newDecision}</Button>
      </div>}
      <label>{t.validation.decision}<select name="finding_decision" value={target ?? ""} onChange={(e) => setStatus(e.target.value as FindingUserStatus)} disabled={busy || query.isFetching || query.isError || changed || !target}>
        {options.map((option) => <option key={option} value={option}>{t.validation.statuses[option]}</option>)}
      </select></label>
      <label>{t.validation.comment}<textarea name="finding_comment" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} rows={3} disabled={mutation.isPending} /></label>
      <ApiProblem error={mutation.error} />
      {mutation.error instanceof ApiError && mutation.error.status === 409 && <p role="alert">{t.validation.conflict}</p>}
      {mutation.error && (!(mutation.error instanceof ApiError) || mutation.error.status >= 500) && <p role="status" className="small muted">{t.validation.decisionUncertain}</p>}
      <Button type="submit" disabled={busy || query.isFetching || query.isError || changed || !target}>{mutation.isPending ? t.validation.saving : t.validation.save}</Button>
    </form>
    <FindingHistory finding={finding} />
  </>;
}

export function FindingCard({ finding }: { finding: Finding }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const savingNow = useRef(false);
  const onSaving = (next: boolean) => { savingNow.current = next; setSaving(next); };
  return <article className="finding">
    <FindingSummary finding={finding} />
    <Dialog open={open} onOpenChange={(next) => {
      if (!savingNow.current) setOpen(next);
    }}>
      <DialogTrigger asChild><Button variant="outline" size="sm">{t.validation.review}</Button></DialogTrigger>
      <DialogContent title={t.validation.reviewTitle} description={t.validation.reviewDescription} dismissible={!saving}>
        {open && <FindingReview id={finding.id} projectId={finding.project_id} onSaving={onSaving} close={() => { onSaving(false); setOpen(false); }} />}
      </DialogContent>
    </Dialog>
  </article>;
}
