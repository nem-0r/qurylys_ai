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
export function boqFlagLabel(flag: string, ru: Dictionary = defaultRu): string {
  const known = enumLabel(ru.boq.flagLabels, flag, "");
  if (known) return known;
  const [kind, role, extra] = flag.split(":");
  const reason = enumLabel(ru.boq.flagLabels, kind, "") ||
    enumLabel({ unparseable: ru.boq.unparseable, ambiguous: ru.boq.ambiguous }, kind, "");
  if (role && !extra && reason) {
    return `${reason}: ${boqCellLabel(role, ru)}`;
  }
  return ru.ui.unknownReason;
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
