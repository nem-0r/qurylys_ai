import type { BoqLine, DocumentPage } from "./api/types";
import { scalePdfBbox, type PdfEvidence } from "./bbox";
import { ru as defaultRu, type Dictionary } from "./i18n";
import { enumLabel } from "./enum-label";

export interface BoqSource {
  key: string;
  label: string;
  page: number;
  evidence?: PdfEvidence;
}
export function boqCellLabel(role: string, ru: Dictionary = defaultRu): string {
  return enumLabel(ru.boq.cells, role, ru.ui.unknownField);
}
const ROLE_FLAGS = ["numeric_out_of_range", "multi_value_cell", "unparseable", "ambiguous", "numeric_scale_rounded"];
const ROLES = ["quantity", "unit_price", "line_total"];
export function boqFlagLabel(flag: string, ru: Dictionary = defaultRu): string {
  const known = enumLabel(ru.boq.flagLabels, flag, "");
  if (known) return known;
  const [kind, role, extra] = flag.split(":");
  const reason = enumLabel(ru.boq.flagLabels, kind, "") ||
    enumLabel({ unparseable: ru.boq.unparseable, ambiguous: ru.boq.ambiguous }, kind, "");
  if (role && !extra && reason) {
    return `${reason}: ${boqCellLabel(role, ru)}`;
  }
  return `${ru.boq.unknownFlag}: ${flag}`;
}
/** Flags that describe one numeric cell are rendered next to that cell. */
export function boqCellFlags(flags: string[], role: string): string[] {
  return ROLE_FLAGS.filter((kind) => flags.includes(`${kind}:${role}`)).map((kind) => `${kind}:${role}`);
}
export interface BoqFlagSummary {
  problems: string[];
  unknown: string[];
  schema?: { label: string; confidence?: number };
}
/** Splits parse flags into problems, unknown codes and technical table metadata. */
export function summarizeBoqFlags(flags: string[], ru: Dictionary = defaultRu): BoqFlagSummary {
  const problems: string[] = [];
  const unknown: string[] = [];
  let schemaKind: string | undefined;
  let confidence: number | undefined;
  const seen = new Set<string>();
  for (const flag of flags) {
    if (seen.has(flag)) continue;
    seen.add(flag);
    const sep = flag.indexOf(":");
    const name = sep < 0 ? flag : flag.slice(0, sep);
    const arg = sep < 0 ? "" : flag.slice(sep + 1);
    if (name === "table_schema" && arg) { schemaKind = arg; continue; }
    if (name === "column_confidence") {
      const n = Number(arg);
      if (arg !== "" && Number.isFinite(n)) { confidence = n; continue; }
      unknown.push(flag); continue;
    }
    if (ROLE_FLAGS.includes(name)) {
      if (ROLES.includes(arg)) continue; // shown at the cell
      if (!arg && ROLES.some((role) => flags.includes(`${name}:${role}`))) continue; // generic duplicate of a cell flag
    }
    if (boqFlagLabel(flag, ru).startsWith(`${ru.boq.unknownFlag}:`)) unknown.push(flag);
    else problems.push(flag);
  }
  const schema = schemaKind === undefined && confidence === undefined ? undefined : {
    label: schemaKind === undefined ? "" : enumLabel(ru.boq.schemaKinds, schemaKind, ru.ui.unknownType),
    confidence,
  };
  return { problems, unknown, schema };
}
export function boqSchemaText(schema: NonNullable<BoqFlagSummary["schema"]>, ru: Dictionary = defaultRu): string {
  const parts = [schema.label && `${ru.boq.schemaLine}: ${schema.label}`];
  if (schema.confidence !== undefined) parts.push(`${schema.label ? "" : `${ru.boq.schemaLine}: `}${ru.boq.columnConfidence} ${Math.round(schema.confidence * 100)}%`);
  return parts.filter(Boolean).join(" · ");
}
/** A split row can cite cells on another page. Never reuse the row's dimensions there. */
export function boqSources(line: BoqLine, pages?: DocumentPage[], ru: Dictionary = defaultRu): BoqSource[] {
  const locations = [
    { key: "row", label: ru.boq.rowSource, page: line.page_no, bbox: line.row_bbox },
    ...Object.entries(line.cells).map(([role, cell]) => ({
      key: `cell:${role}`, label: boqCellLabel(role, ru), page: cell.page_no, bbox: cell.bbox,
    })),
  ];
  return locations.filter((s) => Number.isInteger(s.page) && s.page > 0).map(({ bbox, ...source }) => {
    const page = pages?.find((p) => p.page_no === source.page);
    const width = page?.width ?? (source.page === line.page_no ? line.page_width : undefined);
    const height = page?.height ?? (source.page === line.page_no ? line.page_height : undefined);
    if (bbox?.length === 4 && width !== undefined && height !== undefined) {
      const box: [number, number, number, number] = [bbox[0], bbox[1], bbox[2], bbox[3]];
      try {
        scalePdfBbox(box, width, height, width);
        return { ...source, evidence: { page: source.page, bbox: box, pageWidth: width, pageHeight: height } };
      } catch { /* A page-only source remains useful when no valid overlay is available. */ }
    }
    return source;
  });
}
