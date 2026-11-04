"use client";
import type { RunProgress } from "@/lib/api/research-types";
import { useI18n } from "./i18n-provider";
import { StatusSummary, type StatusCount } from "./ui/status-summary";
/** Outcome success means schema validity, never measured field accuracy. */
export function ResearchStatusSummary({ progress: p }: { progress: RunProgress }) {
  const { t } = useI18n();
  const known = Object.values(p.by_outcome).reduce((sum, count) => sum + (count ?? 0), 0);
  const items: StatusCount[] = [
    { key: "pending", label: t.ui.callPending, count: p.by_status.pending, tone: "neutral" },
    { key: "started", label: t.ui.callStarted, count: p.by_status.started, tone: "info", live: p.status === "in_progress" },
    { key: "ok", label: t.ui.callOk, count: p.by_outcome.ok ?? 0, tone: "success" },
    { key: "invalid_json", label: t.ui.callInvalidJson, count: p.by_outcome.invalid_json ?? 0, tone: "danger" },
    { key: "schema_error", label: t.ui.callSchemaError, count: p.by_outcome.schema_error ?? 0, tone: "danger" },
    { key: "infra_failure", label: t.ui.callInfraFailure, count: p.by_outcome.infra_failure ?? 0, tone: "danger" },
    { key: "unknown", label: t.ui.noOutcome, count: Math.max(0, p.by_status.terminal - known), tone: "neutral" },
  ];
  return <StatusSummary label={t.ui.callStatuses} items={items} />;
}
