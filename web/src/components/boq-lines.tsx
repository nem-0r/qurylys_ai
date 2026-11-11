"use client";
import { formatNumber } from "@/lib/number-format";
import { useI18n } from "./i18n-provider";
import { useId, useRef, useState } from "react";
import type { BoqLine, BoqLinesResponse, DocumentPage } from "@/lib/api/types";
import { boqCellFlags, boqCellLabel, boqFlagLabel, boqSchemaText, summarizeBoqFlags, boqSources, type BoqSource } from "@/lib/boq";
import { formatDecimal } from "@/lib/decimal";
import { enumLabel } from "@/lib/enum-label";
import { Empty } from "./feedback";
import { MethodBadge } from "./ui/badge";
import { Button } from "./ui/button";

export function BoqLineCard({ line, pages, active, onSource, showSchema = true }: {
  line: BoqLine;
  pages?: DocumentPage[];
  active?: boolean;
  showSchema?: boolean;
  onSource: (source: BoqSource) => void;
}) {
  const { t } = useI18n();
  const rowNumber = formatNumber(line.row_index + 1);
  const kind = enumLabel(t.boq.kinds, line.row_kind, t.ui.unknownType);
  const sources = boqSources(line, pages, t);
  const schema = summarizeBoqFlags(line.parse_flags, t);
  const lowConfidence = schema.schema?.confidence !== undefined && schema.schema.confidence < 0.5;
  const summaryRow = ["section", "subtotal", "total", "vat", "total_with_vat"].includes(line.row_kind);
  const costUnit = line.parse_flags.includes("cost_unit:thousand") ? t.boq.costUnitThousand : null;
  return (
    <article className={`field-card boq-line${summaryRow ? " boq-summary-row" : ""}${line.row_kind === "section" ? " boq-section-row" : ""}${active ? " field-active" : ""}`}>
      <div className="field-heading">
        <h3>{t.boq.row} {rowNumber} · {kind}</h3>
        <MethodBadge method={line.method} />
      </div>
      {line.item_code !== null && <p className="boq-code">{t.boq.position}: {line.item_code}</p>}
      <p className="boq-description">{line.description ?? t.boq.missing}</p>
      {line.section && <p className="muted">{t.boq.section}: {line.section}</p>}
      <dl className="boq-values">
        <div><dt>{t.boq.unit}</dt><dd>{line.unit_normalized ?? line.unit_raw ?? t.boq.missing}</dd></div>
        {(["quantity", "unit_price", "line_total"] as const).map((key) => (
          <div key={key}><dt>{t.boq[key]}</dt><dd className="tabular-nums">
            {line[key] === null ? t.boq.missing : formatDecimal(line[key])}
            {costUnit && key !== "quantity" && line[key] !== null && <span className="small boq-cost-unit"> {costUnit}</span>}
            {boqCellFlags(line.parse_flags, key).map((flag) =>
              <p className="small" key={flag} role="note">{boqFlagLabel(flag, t)}</p>)}
          </dd></div>
        ))}
      </dl>
      {showSchema && schema.schema && <p className={`boq-schema small ${lowConfidence ? "boq-schema-warning" : "muted"}`} role={lowConfidence ? "alert" : "note"}>{boqSchemaText(schema.schema, t)}</p>}
      {schema.problems.length > 0 && <div className="boq-flags" role="note">
        <p>{t.boq.flags}</p>
        <ul>{schema.problems.map((flag) => <li key={flag}>{boqFlagLabel(flag, t)}</li>)}</ul>
      </div>}
      {schema.unknown.length > 0 && <ul className="boq-flags-unknown small muted">
        {schema.unknown.map((flag) => <li key={flag}>{boqFlagLabel(flag, t)}</li>)}
      </ul>}
      <div className="boq-sources" role="group" aria-label={`${t.analyzer.source} · ${t.boq.row} ${rowNumber}`}>
        {sources.length ? sources.map((source) => (
          <Button key={source.key} variant="ghost" size="sm" onClick={() => onSource(source)}
            aria-label={`${t.analyzer.source}: ${source.label}, ${t.boq.row.toLowerCase()} ${rowNumber}, ${t.pdf.page.toLowerCase()} ${source.page}`}>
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
  return <BoqSnapshot key={data.extraction_run_id} data={data} pages={pages} activeId={activeId} onSource={onSource} />;
}

// The DTO has no table ID. Group contiguous equal metadata on the same source page;
// repeat at a visible page boundary so paginated/deep-linked rows retain context.
function schemaGroupKey(line: BoqLine): string {
  return JSON.stringify([line.page_no, line.table_mode, [...new Set(line.parse_flags.filter((flag) => flag.startsWith("table_schema:") || flag.startsWith("column_confidence:")))].sort()]);
}
const PAGE_SIZE = 100;

function BoqSnapshot({ data, pages, activeId, onSource }: Parameters<typeof BoqLines>[0]) {
  const { t } = useI18n();
  const activeIndex = data.lines.findIndex((line) => line.id === activeId);
  const activePage = activeIndex < 0 ? undefined : Math.floor(activeIndex / PAGE_SIZE);
  const [navigationState, setNavigationState] = useState({ page: activePage ?? 0, activeId, activePage });
  // Follow a new selection (including asynchronously loaded links), while allowing
  // manual browsing away from an unchanged selection during query/locale refreshes.
  if (navigationState.activeId !== activeId || navigationState.activePage !== activePage) {
    setNavigationState({ page: activePage ?? navigationState.page, activeId, activePage });
  }
  const page = navigationState.page;
  const results = useRef<HTMLDivElement>(null);
  const resultsId = useId();
  const pageCount = Math.max(1, Math.ceil(data.lines.length / PAGE_SIZE));
  const current = Math.min(page, pageCount - 1);
  const start = current * PAGE_SIZE;
  const end = Math.min(start + PAGE_SIZE, data.lines.length);
  function changePage(next: number) {
    setNavigationState({ page: Math.max(0, Math.min(next, pageCount - 1)), activeId, activePage });
    results.current?.focus();
  }
  const navigation = pageCount > 1 && <BoqPagination current={current} pageCount={pageCount} resultsId={resultsId} changePage={changePage} />;
  return <>
    <p className="boq-hint muted">{t.boq.hint}</p>
    {data.extraction_run_id && <p className="boq-run muted">{t.boq.run}: <code>{data.extraction_run_id}</code></p>}
    <div ref={results} id={resultsId} role="region" aria-label={t.boq.title} tabIndex={-1}>
      {navigation}
      {pageCount > 1 && <p className="small muted" role="status">{t.boq.visibleRows}: {formatNumber((start + 1))}–{formatNumber(end)} / {formatNumber(data.lines.length)}</p>}
      {!data.lines.length ? <Empty title={data.extraction_run_id ? t.boq.noRows : t.boq.notProcessed} /> :
        data.lines.slice(start, end).map((line, index, visible) => <BoqLineCard key={line.id} line={line} pages={pages} showSchema={index === 0 || schemaGroupKey(line) !== schemaGroupKey(visible[index - 1])} active={line.id === activeId} onSource={(source) => onSource(line.id, source)} />)}
      {navigation}
    </div>
  </>;
}

function BoqPagination({ current, pageCount, resultsId, changePage }: {
  current: number;
  pageCount: number;
  resultsId: string;
  changePage: (page: number) => void;
}) {
  const { t } = useI18n();
  return <div className="documents-navigation" role="group" aria-label={t.boq.navigation}>
    <Button type="button" variant="outline" size="sm" disabled={current === 0} aria-controls={resultsId} onClick={() => changePage(current - 1)}>{t.ui.previousPage}</Button>
    <form className="boq-page-form" onSubmit={(event) => {
      event.preventDefault();
      const input = event.currentTarget.elements.namedItem("boq-result-page") as HTMLInputElement;
      const value = input.valueAsNumber;
      if (Number.isInteger(value) && value >= 1 && value <= pageCount) changePage(value - 1);
    }}>
      <label className="inline-label">{t.boq.resultPage}
        <input key={current} name="boq-result-page" type="number" min={1} max={pageCount} required defaultValue={current + 1} aria-controls={resultsId} />
        <span>/ {formatNumber(pageCount)}</span>
      </label>
      <Button type="submit" variant="outline" size="sm">{t.boq.goToPage}</Button>
    </form>
    <Button type="button" variant="outline" size="sm" disabled={current === pageCount - 1} aria-controls={resultsId} onClick={() => changePage(current + 1)}>{t.ui.nextPage}</Button>
  </div>;
}
