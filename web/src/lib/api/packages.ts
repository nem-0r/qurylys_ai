import { apiFetch, USE_MOCKS } from "./client";
export type PackageKind = "contract" | "boq" | "drawing" | "specification" | "unknown";
export interface ChecklistItem { kind: Exclude<PackageKind, "unknown">; label: string; min_count: number }
export interface Checklist { id: string; project_id: string; name: string; version: number; source: string | null; parent_id: string | null; user_defined: true; items: ChecklistItem[] }
export interface PackageDecision { seq: number; action: "confirm" | "reclassify" | "dismiss"; classification: PackageKind | null; comment: string | null; actor: string; created_at: string }
export interface PackageEvidence { source: "page_text" | "declared_type"; text?: string; value?: string; page_no?: number; bbox?: number[]; page_width?: number; page_height?: number }
export interface PackageDocument { row_id: string; document_id: string; filename: string; sha256: string; classification: PackageKind; status: string; reason: string; evidence: PackageEvidence[]; review_seq?: number; decision_action?: string | null; history?: PackageDecision[] }
export interface PackageRequirement extends ChecklistItem { row_id: string; found_count: number; status: string; review_seq?: number; decision_action?: string | null; history?: PackageDecision[] }
export interface PackageReport { documents: PackageDocument[]; requirements: PackageRequirement[]; template: Checklist | null; classification_only: boolean; page_scope: "first_page_only" }
export interface PackageRun { id: string; project_id: string; status: string; classifier_version: string; created_at: string; snapshot: PackageReport; current: PackageReport }
export interface PackageSummary { id: string; status: string; created_at: string; template_id: string | null }
export interface ChecklistInput { name: string; source: string | null; items: ChecklistItem[] }
async function request<T>(path: string, body?: unknown): Promise<T> {
  // Existing mock mode must never silently send these writes to a real backend.
  if (USE_MOCKS) throw new Error("Package checks require the real local API");
  const response = await apiFetch(path, body === undefined ? undefined : { method: "POST", body: JSON.stringify(body) });
  return response.json() as Promise<T>;
}
async function collection<T>(path: string): Promise<T[]> {
  const items: T[] = []; let cursor: string | null = null;
  do { const page: { items: T[]; next_cursor: string | null } = await request(`${path}?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`); items.push(...page.items); cursor = page.next_cursor; } while (cursor);
  return items;
}
const project = (id: string) => `/projects/${encodeURIComponent(id)}`;
export const packagesApi = {
  templates: (id: string) => collection<Checklist>(`${project(id)}/package-templates`),
  createTemplate: (id: string, body: ChecklistInput, parent?: string) => request<Checklist>(`${project(id)}/package-templates${parent ? `/${encodeURIComponent(parent)}/versions` : ""}`, body),
  runs: (id: string) => collection<PackageSummary>(`${project(id)}/package-runs`),
  start: (id: string, templateId: string | null) => request<PackageRun>(`${project(id)}/package-runs`, { template_id: templateId }),
  run: (id: string, runId: string) => request<PackageRun>(`${project(id)}/package-runs/${encodeURIComponent(runId)}`),
  decide: (id: string, runId: string, row: string, body: { action: PackageDecision["action"]; expected_seq: number; classification?: PackageKind; comment?: string }) => request<PackageRun>(`${project(id)}/package-runs/${encodeURIComponent(runId)}/rows/${encodeURIComponent(row)}/decisions`, body),
};
