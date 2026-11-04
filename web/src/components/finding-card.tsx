"use client";
import { useI18n } from "./i18n-provider";
import { enumLabel } from "@/lib/enum-label";
import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight } from "lucide-react";
import { api, ApiError } from "@/lib/api/client";
import type { Finding, FindingUserStatus } from "@/lib/api/types";
import { formatDecimal } from "@/lib/decimal";
import { findingSources, findingTransitions } from "@/lib/validation";
import { ApiProblem } from "./api-problem";
import { ErrorState, Loading } from "./feedback";
import { FINDING_TONES, statusTone } from "@/lib/status";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogTrigger } from "./ui/dialog";

export function FindingSummary({ finding }: { finding: Pick<Finding, "evidence" | "document_id" | "affected_field_ids" | "severity" | "status" | "explanation" | "affected_fields" | "affected_lines" | "expected" | "actual" | "rule_id"> & { provenance?: string } }) {
  const { t } = useI18n();
  const sources = findingSources(finding, t);
  return <>
    <div className="finding-top">
      <Badge tone={finding.severity === "error" ? "danger" : finding.severity === "warning" ? "warning" : finding.severity === "info" ? "info" : "neutral"}>
        {enumLabel(t.validation.severity, finding.severity, t.ui.unknownCategory)}
      </Badge>
      <Badge tone={statusTone(FINDING_TONES, finding.status)}>{enumLabel(t.validation.statuses, finding.status, t.ui.unknownStatus)}</Badge>
    </div>
    <p>{finding.explanation}</p>
    <dl>
      <div><dt>{t.validation.affected}</dt><dd>{finding.affected_fields.map((field) => enumLabel(t.fields, field, t.ui.unknownField)).join(", ") || t.validation.noFields}</dd></div>
      {!!finding.affected_lines.length && <div><dt>{t.validation.lines}</dt><dd>{finding.affected_lines.join(", ")}</dd></div>}
      {finding.expected !== null && <div><dt>{t.validation.expected}</dt><dd>{formatDecimal(finding.expected)}</dd></div>}
      {finding.actual !== null && <div><dt>{t.validation.actual}</dt><dd>{formatDecimal(finding.actual)}</dd></div>}
      <div><dt>{t.validation.provenance}</dt><dd><code>{finding.provenance ? `${enumLabel(t.enums.provenance, finding.provenance, t.ui.unknownMethod)} · ` : ""}{finding.rule_id}</code></dd></div>
    </dl>
    <div className="finding-sources">
      {sources.length ? sources.map((source) => <Link key={source.href} href={source.href} className="text-link">{source.label}<ArrowUpRight size={14} aria-hidden="true" /></Link>) : <span className="small muted">{t.validation.noSource}</span>}
    </div>
  </>;
}

export function FindingHistory({ finding }: { finding: Finding }) {
  const { t, formatLocale } = useI18n();
  return <details className="finding-history">
    <summary>{t.validation.history} ({finding.events?.length ?? 0})</summary>
    {finding.events?.length ? <ol>{finding.events.map((event) => <li key={event.seq}>
      <span>{event.from_status ? `${enumLabel(t.validation.statuses, event.from_status, t.ui.unknownStatus)} → ` : ""}{enumLabel(t.validation.statuses, event.to_status, t.ui.unknownStatus)}</span>
      <div className="small muted">{new Date(event.created_at).toLocaleString(formatLocale)} · {event.actor}</div>
      {event.comment && <p>{event.comment}</p>}
    </li>)}</ol> : <p className="small muted">{t.validation.noHistory}</p>}
  </details>;
}

function FindingReview({ id, projectId, close }: { id: string; projectId: string; close: () => void }) {
  const { t } = useI18n();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["finding", id], queryFn: () => api.finding(id), staleTime: 0 });
  const [status, setStatus] = useState<FindingUserStatus>("confirmed");
  const [comment, setComment] = useState("");
  const mutation = useMutation({
    mutationFn: ({ version, target }: { version: number; target: FindingUserStatus }) => api.updateFinding(id, { status: target, expected_version: version, comment: comment.trim() || null }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["findings", projectId] });
      close();
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) {
        client.invalidateQueries({ queryKey: ["finding", id] });
        client.invalidateQueries({ queryKey: ["findings", projectId] });
      }
    },
  });
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} retry={query.refetch} />;
  const finding = query.data;
  const options = Object.hasOwn(findingTransitions, finding.status) ? findingTransitions[finding.status] : [];
  const target = options.includes(status) ? status : options[0];
  return <>
    <p>{finding.explanation}</p>
    <p className="small muted"><Badge tone={statusTone(FINDING_TONES, finding.status)}>{enumLabel(t.validation.statuses, finding.status, t.ui.unknownStatus)}</Badge> · v{finding.version}</p>
    <form className="finding-review" onSubmit={(event) => {
      event.preventDefault();
      if (target && !query.isFetching && !mutation.isPending) mutation.mutate({ version: finding.version, target });
    }}>
      <label>{t.validation.decision}<select value={target ?? ""} onChange={(e) => setStatus(e.target.value as FindingUserStatus)} disabled={mutation.isPending || query.isFetching || !target}>
        {options.map((option) => <option key={option} value={option}>{t.validation.statuses[option]}</option>)}
      </select></label>
      <label>{t.validation.comment}<textarea value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} rows={3} disabled={mutation.isPending} /></label>
      <ApiProblem error={mutation.error} />
      {mutation.error instanceof ApiError && mutation.error.status === 409 && <p role="alert">{t.validation.conflict}</p>}
      <Button type="submit" disabled={mutation.isPending || query.isFetching || !target}>{mutation.isPending ? t.validation.saving : t.validation.save}</Button>
    </form>
    <FindingHistory finding={finding} />
  </>;
}

export function FindingCard({ finding }: { finding: Finding }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return <article className="finding">
    <FindingSummary finding={finding} />
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline" size="sm">{t.validation.review}</Button></DialogTrigger>
      <DialogContent title={t.validation.reviewTitle} description={t.validation.reviewDescription}>
        {open && <FindingReview id={finding.id} projectId={finding.project_id} close={() => setOpen(false)} />}
      </DialogContent>
    </Dialog>
  </article>;
}
