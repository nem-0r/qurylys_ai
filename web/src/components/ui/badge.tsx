import type { BadgeTone } from "@/lib/status";
import { JOB_BADGES } from "@/lib/status";
import type { JobStatus } from "@/lib/api/types";
export function Badge({
  children,
  tone = "neutral",
}: {
  children: React.ReactNode;
  tone?: BadgeTone;
}) {
  return (
    <span className={`badge badge-${tone}`}>
      <span className="badge-dot" />
      {children}
    </span>
  );
}
export function JobBadge({ status }: { status: JobStatus }) {
  const badge = JOB_BADGES[status];
  return <Badge tone={badge.tone}>{badge.label}</Badge>;
}
