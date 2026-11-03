import type { BoqLine, BoqLinesResponse, DocumentPage } from "@/lib/api/types";
import { boqCellLabel, boqFlagLabel, boqSources, type BoqSource } from "@/lib/boq";
import { formatDecimal } from "@/lib/decimal";
import { ru } from "@/lib/i18n";
import { Empty } from "./feedback";
import { Button } from "./ui/button";

export function BoqLineCard({ line, pages, active, onSource }: {
  line: BoqLine;
  pages?: DocumentPage[];
  active?: boolean;
  onSource: (source: BoqSource) => void;
}) {
  const kind = ru.boq.kinds[line.row_kind as keyof typeof ru.boq.kinds];
  const sources = boqSources(line, pages);
  return (
    <article className={`field-card boq-line${active ? " field-active" : ""}`}>
      <div className="field-heading">
        <h3>{ru.boq.row} {line.row_index + 1} · {kind ?? `${ru.boq.kinds.unknown}: ${line.row_kind}`}</h3>
        <span className="method">{ru.analyzer.methods[line.method as keyof typeof ru.analyzer.methods] ?? line.method}</span>
      </div>
      {line.item_code !== null && <p className="boq-code">{ru.boq.position}: {line.item_code}</p>}
      <p className="boq-description">{line.description ?? ru.boq.missing}</p>
      {line.section && <p className="muted">{ru.boq.section}: {line.section}</p>}
      <dl className="boq-values">
        <div><dt>{ru.boq.unit}</dt><dd>{line.unit_normalized ?? line.unit_raw ?? ru.boq.missing}</dd></div>
        {(["quantity", "unit_price", "line_total"] as const).map((key) => (
          <div key={key}><dt>{ru.boq[key]}</dt><dd className="tabular-nums">{line[key] === null ? ru.boq.missing : formatDecimal(line[key])}</dd></div>
        ))}
      </dl>
      {line.parse_flags.length > 0 && <div className="boq-flags" role="note">
        <p>{ru.boq.flags}</p>
        <ul>{line.parse_flags.map((flag, i) => <li key={`${flag}-${i}`}>{boqFlagLabel(flag)}</li>)}</ul>
      </div>}
      <div className="boq-sources" role="group" aria-label={`${ru.analyzer.source} · ${ru.boq.row} ${line.row_index + 1}`}>
        {sources.length ? sources.map((source) => (
          <Button key={source.key} variant="ghost" size="sm" onClick={() => onSource(source)}
            aria-label={`${ru.analyzer.source}: ${source.label}, ${ru.boq.row.toLowerCase()} ${line.row_index + 1}, ${ru.pdf.page.toLowerCase()} ${source.page}`}>
            {source.label} · {ru.pdf.page} {source.page}
          </Button>
        )) : <span className="muted">{ru.analyzer.noSource}</span>}
      </div>
      <details className="boq-raw">
        <summary>{ru.boq.raw}</summary>
        <dl>
          <div><dt>{ru.boq.method}</dt><dd>{line.method}</dd></div>
          <div><dt>{ru.boq.tableMode}</dt><dd>{line.table_mode}</dd></div>
          {Object.entries(line.cells).map(([role, cell]) => <div key={role}><dt>{boqCellLabel(role)}</dt><dd>{cell.text || ru.boq.missing}</dd></div>)}
          {(["quantity", "unit_price", "line_total"] as const).map((role) => <div key={`raw-${role}`}><dt>{ru.boq[role]} · {ru.boq.rawValue}</dt><dd>{line[`${role}_raw`] ?? ru.boq.missing}</dd></div>)}
          <div><dt>{ru.boq.unit} · {ru.boq.rawValue}</dt><dd>{line.unit_raw ?? ru.boq.missing}</dd></div>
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
  return <>
    <p className="boq-hint muted">{ru.boq.hint}</p>
    {data.extraction_run_id && <p className="boq-run muted">{ru.boq.run}: <code>{data.extraction_run_id}</code></p>}
    {!data.lines.length ? <Empty title={data.extraction_run_id ? ru.boq.noRows : ru.boq.notProcessed} /> :
      data.lines.map((line) => <BoqLineCard key={line.id} line={line} pages={pages} active={line.id === activeId} onSource={(source) => onSource(line.id, source)} />)}
  </>;
}
