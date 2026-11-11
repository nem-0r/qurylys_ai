import type {
  AnnotationEvidence, AnnotationSchema, LabelFlag, LabelIn, LabelOut,
} from "./api/annotation-types";
import { formatNumber } from "./number-format";

/** Local editing state of one labelled unit (document field, or one BoQ cell). */
export interface Cell {
  flag: LabelFlag;
  raw: string;
  evidence?: AnnotationEvidence;
  /** Optional note. For BoQ it is kept on the line's `row_kind` unit (one note per line). */
  comment?: string;
}
export type Cells = Record<string, Cell>;

export const NAME_KEY = "qurylys-annotator-name";
export const NO_LINES = "<no lines labelled>";
export const BOQ_COLUMNS = ["item_code", "description", "unit", "quantity", "unit_price", "line_total"] as const;
export const BOQ_FIELDS = ["row_kind", ...BOQ_COLUMNS] as const;
export const CONTRACT_FIELDS = [
  "contract_number", "contract_date", "customer", "contractor",
  "total_amount", "currency", "completion_deadline",
] as const;

export const unitKey = (field: string, lineKey = "") => `${field}|${lineKey}`;
export function splitUnitKey(key: string): { field: string; lineKey: string } {
  const at = key.indexOf("|");
  return { field: key.slice(0, at), lineKey: key.slice(at + 1) };
}

/** Rebuild editing state from the annotator's own saved labels (latest per unit). */
export function cellsFromLabels(labels: readonly LabelOut[]): Cells {
  const cells: Cells = {};
  for (const label of labels) {
    cells[unitKey(label.field_name, label.line_key)] = {
      flag: label.flag,
      raw: label.flag === "value" ? (label.raw_value ?? "") : "",
      ...(label.evidence ? { evidence: label.evidence } : {}),
      ...(label.comment ? { comment: label.comment } : {}),
    };
  }
  return cells;
}

const isFilled = (cell: Cell | undefined): cell is Cell =>
  !!cell && (cell.flag !== "value" || cell.raw.trim() !== "");

/** Labels to send. Empty "value" cells are omitted: never invent not_present for the annotator. */
export function labelsFromCells(cells: Cells): LabelIn[] {
  const labels: LabelIn[] = [];
  for (const [key, cell] of Object.entries(cells)) {
    if (!isFilled(cell)) continue;
    const { field, lineKey } = splitUnitKey(key);
    labels.push({
      field_name: field,
      line_key: lineKey,
      flag: cell.flag,
      raw_value: cell.flag === "value" ? cell.raw.trim() : null,
      evidence: cell.evidence ?? null,
      comment: cell.comment?.trim() || null,
    });
  }
  return labels;
}

export function parseLineKey(lineKey: string): { page: number; row: number } | null {
  const match = /^p(\d{1,4}):r(\d{1,4})$/.exec(lineKey);
  return match ? { page: Number(match[1]), row: Number(match[2]) } : null;
}
export function lineKeysOf(cells: Cells): string[] {
  const keys = new Set<string>();
  for (const key of Object.keys(cells)) {
    const { lineKey } = splitUnitKey(key);
    if (lineKey) keys.add(lineKey);
  }
  return [...keys].sort((a, b) => {
    const x = parseLineKey(a), y = parseLineKey(b);
    return x && y ? x.page - y.page || x.row - y.row : a.localeCompare(b);
  });
}
export function nextLineKey(lineKeys: readonly string[], page: number): string {
  const rows = lineKeys.map(parseLineKey).filter((p) => p?.page === page).map((p) => p!.row);
  return `p${page}:r${Math.max(0, ...rows) + 1}`;
}

/** Client pre-check mirroring the server rule; server `missing` uses the same unit format. */
export function missingUnits(schema: AnnotationSchema, cells: Cells, lineKeys: readonly string[] = lineKeysOf(cells)): string[] {
  if (schema === "contract_v1") {
    return CONTRACT_FIELDS.filter((field) => !isFilled(cells[unitKey(field)]));
  }
  if (!lineKeys.length) return [NO_LINES];
  return lineKeys.flatMap((lineKey) =>
    BOQ_FIELDS.filter((field) => !isFilled(cells[unitKey(field, lineKey)])).map((field) => `${field}/${lineKey}`));
}
/** `unit/p2:r3` -> cell key. Document-level `contract_date` has an empty line key. */
export function missingToKey(item: string): string | null {
  if (item === NO_LINES) return null;
  const slash = item.indexOf("/");
  return slash < 0 ? unitKey(item) : unitKey(item.slice(0, slash), item.slice(slash + 1));
}

/** Evidence normalised for the API: only page/bbox/text, bbox must be a proper rectangle. */
export function pointsEvidence(page: number, bbox?: readonly number[] | null, text?: string | null): AnnotationEvidence {
  const evidence: AnnotationEvidence = { page_no: page };
  if (bbox && bbox.length === 4 && bbox[0] < bbox[2] && bbox[1] < bbox[3]) {
    evidence.bbox = [bbox[0], bbox[1], bbox[2], bbox[3]].map((v) => Math.round(v * 10) / 10) as [number, number, number, number];
  }
  if (text?.trim()) evidence.text = text.trim();
  return evidence;
}

export function loadAnnotatorName(): string {
  try { return localStorage.getItem(NAME_KEY) ?? ""; } catch { return ""; }
}
export function saveAnnotatorName(name: string): void {
  try { localStorage.setItem(NAME_KEY, name); } catch { /* Private mode: the name just is not remembered. */ }
}

/** 0..1 -> "83,3 %" (NBSP, decimal comma). */
export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${formatNumber(value * 100, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} %`;
}
export function formatInterval(interval: readonly number[] | null | undefined): string {
  if (!interval || interval.length !== 2) return "—";
  return `${formatPercent(interval[0])} – ${formatPercent(interval[1])}`;
}
export function formatKappa(value: number | null | undefined): string {
  return value === null || value === undefined || !Number.isFinite(value)
    ? "—" : formatNumber(value, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** Group keys sort: pure rule first, then rule+llm, then anything else. */
export function groupOrder(keys: readonly string[]): string[] {
  const rank = (key: string) => key === "rule" ? 0 : key === "rule+llm" ? 1 : 2;
  return [...keys].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

export const ADJUDICATOR_KEY = "qurylys-adjudicator-name";
export function loadAdjudicatorName(): string {
  try { return localStorage.getItem(ADJUDICATOR_KEY) ?? ""; } catch { return ""; }
}
export function saveAdjudicatorName(name: string): void {
  try { localStorage.setItem(ADJUDICATOR_KEY, name); } catch { /* Not remembered in private mode. */ }
}

export interface UnitError { code: string; message: string }
/** Per-label errors of a 422 `invalid-label` problem, keyed like cells (`field|lineKey`). */
export function labelErrorsOf(problem: { errors?: unknown } | undefined): Record<string, UnitError> {
  const out: Record<string, UnitError> = {};
  if (!Array.isArray(problem?.errors)) return out;
  for (const item of problem.errors as unknown[]) {
    if (typeof item !== "object" || item === null) continue;
    const e = item as Record<string, unknown>;
    if (typeof e.field_name !== "string" || typeof e.code !== "string") continue;
    const key = unitKey(e.field_name, typeof e.line_key === "string" ? e.line_key : "");
    out[key] ??= { code: e.code, message: typeof e.message === "string" ? e.message : "" };
  }
  return out;
}

/** Groups with fewer scored units than this are flagged as "not enough data". */
export const SMALL_N = 10;
export const isSmallN = (n: number): boolean => n < SMALL_N;

const LANGUAGE_ORDER = ["ru", "kk", "mixed", "und"] as const;
/** Language buckets in a stable order (ru, kk, mixed, und); unknown keys last, alphabetically. */
export function languageOrder(keys: readonly string[]): string[] {
  const rank = (key: string) => {
    const i = (LANGUAGE_ORDER as readonly string[]).indexOf(key);
    return i < 0 ? LANGUAGE_ORDER.length : i;
  };
  return [...keys].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

/** Normalises Document.language (ru|kk|mixed|unknown) to a bucket key (ru|kk|mixed|und). */
export function languageBucket(value: string | null | undefined): string {
  return value === "ru" || value === "kk" || value === "mixed" ? value : "und";
}
