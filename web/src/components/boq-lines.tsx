"use client";
import { useI18n } from "./i18n-provider";
import type { BoqLine, BoqLinesResponse, DocumentPage } from "@/lib/api/types";
import { boqCellLabel, boqFlagLabel, boqSources, type BoqSource } from "@/lib/boq";
import { formatDecimal } from "@/lib/decimal";
import { enumLabel } from "@/lib/enum-label";
import { Empty } from "./feedback";
import { MethodBadge } from "./ui/badge";
import { Button } from "./ui/button";

export function BoqLineCard({ line, pages, active, onSource }: {
  line: BoqLine;
  pages?: DocumentPage[];
  active?: boolean;
  onSource: (source: BoqSource) => void;
}) {
  const { t } = useI18n();
  const kind = enumLabel(t.boq.kinds, line.row_kind, t.ui.unknownType);
  const sources = boqSources(line, pages, t);
  return (
    <article className={`field-card boq-line${active ? " field-active" : ""}`}>
      <div className="field-heading">
        <h3>{t.boq.row} {line.row_index + 1} · {kind}</h3>
        <MethodBadge method={line.method} />
      </div>
      {line.item_code !== null && <p className="boq-code">{t.boq.position}: {line.item_code}</p>}
      <p className="boq-description">{line.description ?? t.boq.missing}</p>
      {line.section && <p className="muted">{t.boq.section}: {line.section}</p>}
      <dl className="boq-values">
        <div><dt>{t.boq.unit}</dt><dd>{line.unit_normalized ?? line.unit_raw ?? t.boq.missing}</dd></div>
        {(["quantity", "unit_price", "line_total"] as const).map((key) => (
          <div key={key}><dt>{t.boq[key]}</dt><dd className="tabular-nums">{line[key] === null ? t.boq.missing : formatDecimal(line[key])}</dd></div>
        ))}
      </dl>
      {line.parse_flags.length > 0 && <div className="boq-flags" role="note">
        <p>{t.boq.flags}</p>
        <ul>{line.parse_flags.map((flag, i) => <li key={`${flag}-${i}`}>{boqFlagLabel(flag, t)}</li>)}</ul>
      </div>}
      <div className="boq-sources" role="group" aria-label={`${t.analyzer.source} · ${t.boq.row} ${line.row_index + 1}`}>
        {sources.length ? sources.map((source) => (
          <Button key={source.key} variant="ghost" size="sm" onClick={() => onSource(source)}
            aria-label={`${t.analyzer.source}: ${source.label}, ${t.boq.row.toLowerCase()} ${line.row_index + 1}, ${t.pdf.page.toLowerCase()} ${source.page}`}>
            {source.label} · {t.pdf.page} {source.page}
          </Button>
        )) : <span className="muted">{t.analyzer.noSource}</span>}
      </div>
      <details className="boq-raw">
        <summary>{t.boq.raw}</summary>
        <dl>
          <div><dt>{t.boq.method}</dt><dd>{enumLabel(t.analyzer.methods, line.method, t.ui.unknownMethod)}</dd></div>
          <div><dt>{t.boq.tableMode}</dt><dd>{enumLabel(t.enums.tableMode, line.table_mode, t.ui.unknownType)}</dd></div>
          {Object.entries(line.cells).map(([role, cell]) => <div key={role}><dt>{boqCellLabel(role, t)}</dt><dd>{cell.text || t.boq.missing}</dd></div>)}
          {(["quantity", "unit_price", "line_total"] as const).map((role) => <div key={`raw-${role}`}><dt>{t.boq[role]} · {t.boq.rawValue}</dt><dd>{line[`${role}_raw`] ?? t.boq.missing}</dd></div>)}
          <div><dt>{t.boq.unit} · {t.boq.rawValue}</dt><dd>{line.unit_raw ?? t.boq.missing}</dd></div>
        </dl>
      </details>
    </article>
  );
}

export function BoqLines({ data, pages, activeId, onSource }: {
  data: BoqLinesResponse;
  pages?: DocumentPage[];
  activeId?: string;
  onSource: (id: string, source: BoqSource) => void;
}) {
  const { t } = useI18n();
  return <>
    <p className="boq-hint muted">{t.boq.hint}</p>
    {data.extraction_run_id && <p className="boq-run muted">{t.boq.run}: <code>{data.extraction_run_id}</code></p>}
    {!data.lines.length ? <Empty title={data.extraction_run_id ? t.boq.noRows : t.boq.notProcessed} /> :
      data.lines.map((line) => <BoqLineCard key={line.id} line={line} pages={pages} active={line.id === activeId} onSource={(source) => onSource(line.id, source)} />)}
  </>;
}
