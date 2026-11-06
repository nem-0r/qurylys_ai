"use client";
import { formatNumber } from "@/lib/number-format";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { useEffect } from "react";
import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import { useJob } from "@/lib/api/polling";
import type { Job } from "@/lib/api/types";
import { enumLabel } from "@/lib/enum-label";
import { ApiError } from "@/lib/api/client";
import { canCancelJob, cancelDocumentJob, isActiveJob, refreshJobDocument } from "@/lib/jobs";
import { Badge, JobBadge } from "./ui/badge";
import { ApiProblem } from "./api-problem";
import { Button } from "./ui/button";

/** Display persisted statuses, never infer a successful stage from a timing value. */
export function JobStages({ job }: { job: Job }) {
  const { t } = useI18n();
  const stages = job.stages ?? [];
  const tones = { succeeded: "success", failed: "danger", skipped: "muted" } as const;
  return <details className="job-stages" open={job.status === "PARTIALLY_COMPLETED"}>
    <summary>{t.jobStages.stages}{typeof job.latest_attempt_no === "number" && job.latest_attempt_no > 0 ? ` · ${t.jobStages.stageAttempt} ${formatNumber(job.latest_attempt_no)}` : ""}</summary>
    <p className="small muted">{stages.length ? t.jobStages.stageRecorded : isActiveJob(job.status) ? t.jobStages.stagesPending : t.jobStages.stagesUnknown}</p>
    {!!stages.length && <ul>{stages.map((stage) => <li key={stage.stage}>
      <span>{enumLabel(t.jobStages.stageNames, stage.stage, t.ui.unknownCategory)}</span>{" · "}
      <Badge tone={Object.hasOwn(tones, stage.status) ? tones[stage.status] : "neutral"}>{enumLabel(t.jobStages.stageStatuses, stage.status, t.jobStages.stageStatuses.unknown)}</Badge>
      {typeof stage.duration_ms === "number" && Number.isFinite(stage.duration_ms) && stage.duration_ms >= 0 && <span className="small muted"> · {formatNumber(stage.duration_ms)} {t.jobStages.stageDuration}</span>}
      {stage.status === "failed" && <p className="small error">{t.jobStages.stageFailure}</p>}
    </li>)}</ul>}
  </details>;
}

/** Only exact public reason codes are interpreted; raw native error strings stay hidden. */
export function JobCoverageReasons({ job }: { job: Job }) {
  const { t } = useI18n();
  const reasons = [...new Set((job.stages ?? [])
    .filter((stage) => stage.status !== "succeeded")
    .map((stage) => enumLabel(t.jobStages.coverageReasons, stage.error_code, ""))
    .filter(Boolean))];
  if (!reasons.length && job.status !== "PARTIALLY_COMPLETED") return null;
  return <aside className="notice" role="note" aria-label={t.jobStages.coverageTitle}>
    <strong>{t.jobStages.coverageTitle}</strong>
    {reasons.length ? <ul>{reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul> : <p>{t.jobStages.coverageUnknown}</p>}
  </aside>;
}

export function JobStatusPanel({ job, cancelling, onCancel, error = null, pollError = null, retry, showAnalyzerLink = true }: {
  job: Job;
  cancelling: boolean;
  onCancel: () => void;
  error?: Error | null;
  pollError?: Error | null;
  retry?: () => unknown;
  showAnalyzerLink?: boolean;
}) {
  const { t } = useI18n();
  const waiting = isActiveJob(job.status) && job.cancel_requested;
  return (
    <div className="job-progress">
      <div className="job-progress-actions">
        <span aria-live="polite"><JobBadge status={job.status} /></span>
        {canCancelJob(job) && <Button type="button" variant="outline" size="sm" disabled={cancelling} onClick={onCancel}>
          {cancelling ? t.jobs.cancelling : t.jobs.cancel}
        </Button>}
        {["COMPLETED", "PARTIALLY_COMPLETED"].includes(job.status) && job.document_id && showAnalyzerLink && (
          <Link className="text-link" href={`/analyzer?document=${encodeURIComponent(job.document_id)}`}>
            {t.jobs.openAnalyzer}
          </Link>
        )}
      </div>
      <p className="small muted" role="status">{waiting ? t.jobs.cancelRequested : cancelling && canCancelJob(job) ? t.jobs.cancelling : ""}</p>
      {job.error && <p className="error">{enumLabel(t.enums.jobError, job.error.category, t.ui.unknownCategory)}</p>}
      <JobCoverageReasons job={job} />
      <JobStages job={job} />
      <ApiProblem error={error} />
      {error && <p className="small">{error instanceof ApiError && error.status === 409 ? t.jobs.cancelConflict : t.jobs.cancelUncertain}</p>}
      <ApiProblem error={pollError} />
      {pollError && retry && <Button type="button" variant="outline" size="sm" onClick={() => retry()}>{t.common.retry}</Button>}
    </div>
  );
}

export function JobControls({ job, pollError = null, retry, showAnalyzerLink = true }: {
  job: Job;
  pollError?: Error | null;
  retry?: () => unknown;
  showAnalyzerLink?: boolean;
}) {
  const client = useQueryClient();
  const mutationKey = ["cancel-job", job.id];
  const mutation = useMutation({ mutationKey, mutationFn: () => cancelDocumentJob(client, job), retry: false });
  // A just-uploaded job can appear both in the upload receipt and document table.
  const cancelling = useIsMutating({ mutationKey, exact: true }) > 0;
  return <JobStatusPanel job={job} cancelling={cancelling} onCancel={() => {
    if (client.isMutating({ mutationKey, exact: true }) === 0) mutation.mutate();
  }} error={mutation.error} pollError={pollError} retry={retry} showAnalyzerLink={showAnalyzerLink} />;
}

export function JobProgress({ initial, projectId }: { initial: Job; projectId?: string }) {
  const query = useJob(initial.id, initial, projectId);
  const client = useQueryClient();
  const job = query.data ?? initial;
  useEffect(() => {
    if (!isActiveJob(job.status) && job.document_id) {
      void refreshJobDocument(client, job.document_id);
    }
  }, [client, job.status, job.document_id]);
  return <JobControls key={job.id} job={job} pollError={query.error} retry={query.refetch} />;
}
