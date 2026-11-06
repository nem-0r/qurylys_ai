"use client";
import { formatNumber } from "@/lib/number-format";
import { useId, useState } from "react";
import type { BadgeTone } from "@/lib/status";
import { useI18n } from "../i18n-provider";
import { StatusBadge, StatusDot } from "./badge";
export type StatusCount = { key: string; label: string; count: number; tone: BadgeTone; live?: boolean };
/** Counts are disjoint, server-derived buckets. The bar duplicates the labelled list. */
export function StatusSummary({ label, items }: { label: string; items: StatusCount[] }) {
  const { t } = useI18n();
  const [showAll, setShowAll] = useState(false);
  const legendId = useId();
  const total = items.reduce((sum, item) => sum + item.count, 0);
  const hasEmpty = items.some((item) => item.count === 0);
  return <section className="status-summary" aria-label={label}>
    <div className="status-summary-heading"><h3>{label}</h3><span className="tabular-nums">{formatNumber(total)}</span></div>
    <div className="status-summary-bar" aria-hidden="true">
      {items.filter((item) => item.count > 0).map((item) => <span key={item.key} className={`status-segment status-tone-${item.tone}`} style={{ flexGrow: item.count }} />)}
    </div>
    {total === 0 && <p className="small muted">{t.ui.summaryEmpty}</p>}
    <ul id={legendId} className="status-summary-legend">{items.filter((item) => showAll || item.count > 0).map((item) => <li key={item.key}>
      <StatusDot tone={item.tone} live={item.live && item.count > 0} />
      <StatusBadge tone={item.tone} live={item.live && item.count > 0}>{item.label}</StatusBadge>
      <strong className="tabular-nums" data-count={item.count}>{formatNumber(item.count)}</strong>
    </li>)}</ul>
    {hasEmpty && <button type="button" className="text-link status-summary-toggle" aria-expanded={showAll} aria-controls={legendId} onClick={() => setShowAll((value) => !value)}>
      {showAll ? t.ui.showFewerStatuses : t.ui.showAllStatuses}
    </button>}
  </section>;
}
