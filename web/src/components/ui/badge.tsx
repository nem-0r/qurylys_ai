"use client";
import type { ReactNode } from "react";
import {
  CheckCircle2, Info, TriangleAlert, CircleX, CircleDashed, CircleMinus,
  LoaderCircle, Braces, ScanText, ListFilter, Image, MapPin, MapPinOff,
  type LucideIcon,
} from "lucide-react";
import { useI18n } from "../i18n-provider";
import type { BadgeTone } from "@/lib/status";
import { CALL_TONES, JOB_BADGES, statusTone } from "@/lib/status";
import type { ExtractedField, JobStatus } from "@/lib/api/types";
import { locatedFieldEvidence } from "@/lib/evidence";
import { callLabel, enumLabel } from "@/lib/enum-label";

const icons: Record<BadgeTone, LucideIcon> = {
  success: CheckCircle2, info: Info, warning: TriangleAlert, danger: CircleX,
  neutral: CircleDashed, muted: CircleMinus,
};
type StatusProps = { children?: ReactNode; tone?: BadgeTone; live?: boolean; icon?: LucideIcon };

/** Decorative only: always pair with a visible label (as the shared badges do). */
export function StatusDot({ tone = "neutral", live = false }: { tone?: BadgeTone; live?: boolean }) {
  return <span aria-hidden="true" className={`status-dot status-tone-${tone}${live ? " status-live-dot" : ""}`} />;
}
export function StatusBadge({ children, tone = "neutral", live = false, icon, pill = false }: StatusProps & { pill?: boolean }) {
  const Icon = live ? LoaderCircle : (icon ?? icons[tone]);
  return <span className={`badge badge-${tone}${pill ? " status-pill" : ""}`} data-live={live || undefined}>
    <Icon aria-hidden="true" size={13} className={live ? "status-live-icon" : undefined} />
    <span>{children}</span>
  </span>;
}
export function StatusPill(props: StatusProps) { return <StatusBadge {...props} pill />; }
/** Compatibility entry point; all existing consumers share the same status tokens and glyphs. */
export const Badge = StatusBadge;
export function JobBadge({ status }: { status: JobStatus }) {
  const { t } = useI18n();
  return <StatusBadge tone={Object.hasOwn(JOB_BADGES, status) ? JOB_BADGES[status].tone : "neutral"} live={["QUEUED", "PROCESSING", "RETRYING"].includes(status)}>{Object.hasOwn(JOB_BADGES, status) ? enumLabel(t.jobs, status, t.ui.unknownStatus) : t.ui.unknownStatus}</StatusBadge>;
}
const methodIcons: Record<string, LucideIcon> = { rule: ListFilter, ocr: ScanText, llm: Braces, vlm: Image };
export function MethodBadge({ method }: { method: string }) {
  const { t } = useI18n();
  return <StatusPill icon={Object.hasOwn(methodIcons, method) ? methodIcons[method] : undefined}>{enumLabel(t.analyzer.methods, method, t.ui.unknownMethod)}</StatusPill>;
}
/** Location is a provenance cue, never a claim of extraction accuracy. */
export function EvidenceBadge({ field }: { field: Pick<ExtractedField, "evidence_status" | "evidence" | "current_value"> }) {
  const { t } = useI18n();
  const located = !!locatedFieldEvidence(field);
  return <StatusPill tone={located ? "info" : field.current_value === null ? "neutral" : "warning"} icon={located ? MapPin : MapPinOff}>
    {located ? t.ui.evidenceLocated : t.ui.evidenceUnlocated}
  </StatusPill>;
}
export function CallBadge({ value }: { value: string | null }) {
  const { t } = useI18n();
  return <StatusBadge tone={value ? statusTone(CALL_TONES, value) : "neutral"} live={value === "started"}>
    {callLabel(value, t)}
  </StatusBadge>;
}
