import { ApiError } from "../client";
import type { Finding, FindingCounts, FindingPatch, FindingsOptions, FindingsPage, ValidationRun } from "../types";
import { findingTransitions } from "@/lib/validation";
import { ru } from "@/lib/i18n";

const copy = <T>(value: T): T => structuredClone(value);
const stamp = "2026-01-01T00:00:00Z";
const demoRun: ValidationRun = {
  id: "demo-validation", project_id: "demo-project", status: "completed",
  rules_version: "synthetic-fixture", counts: null, error: null,
  created_at: stamp, finished_at: stamp,
};
const runs = new Map([[demoRun.id, demoRun]]);
const latest = new Map([[demoRun.project_id, demoRun.id]]);
const findings: Finding[] = [{
  id: "finding-demo", validation_run_id: demoRun.id, project_id: demoRun.project_id,
  document_id: "demo-contract", category: "missing", severity: "warning",
  rule_id: "synthetic.required_deadline", subject_key: "synthetic.deadline",
  explanation: ru.fixtures.finding, expected: null, actual: null, details: {},
  affected_fields: ["completion_deadline"], affected_lines: [], affected_field_ids: [],
  affected_boq_line_ids: [], evidence: [], provenance: ru.fixtures.provenance,
  status: "open", version: 1, previous_finding_id: null,
  created_at: stamp, updated_at: stamp, events: [],
}];
function counts(items: Finding[]): FindingCounts {
  const result: FindingCounts = { total: items.length, by_category: {}, by_severity: {}, by_status: {} };
  for (const item of items) {
    for (const [group, value] of [[result.by_category, item.category], [result.by_severity, item.severity], [result.by_status, item.status]] as const) {
      group[value] = (group[value] ?? 0) + 1;
    }
  }
  return result;
}
function get(id: string) {
  const finding = findings.find((f) => f.id === id);
  if (!finding) throw new ApiError(404, { title: "Finding not found", status: 404 });
  return finding;
}
export const validationMock = {
  async validate(projectId: string): Promise<ValidationRun> {
    // Explicit fixture replay only. Uploaded files are never processed or evaluated here.
    const oldId = latest.get(projectId);
    const now = new Date().toISOString();
    const run: ValidationRun = { ...demoRun, id: crypto.randomUUID(), project_id: projectId, created_at: now, finished_at: now };
    const items = findings.filter((f) => f.project_id === projectId && f.validation_run_id === oldId).map((f): Finding => ({
      ...copy(f), id: crypto.randomUUID(), validation_run_id: run.id, previous_finding_id: f.id,
      version: 1, created_at: now, updated_at: now, events: [],
    }));
    findings.push(...items);
    run.counts = { ...counts(items) };
    runs.set(run.id, run);
    latest.set(projectId, run.id);
    return copy(run);
  },
  async findingsPage(projectId: string, options: FindingsOptions = {}): Promise<FindingsPage> {
    const runId = options.run_id ?? latest.get(projectId);
    const run = runId ? runs.get(runId) : undefined;
    if (options.run_id && run?.project_id !== projectId) throw new ApiError(404, { title: "Validation run not found", status: 404 });
    const items = findings.filter((f) => f.project_id === projectId && f.validation_run_id === runId);
    const filtered = items.filter((f) => (["category", "severity", "status"] as const).every((key) => !options[key] || f[key] === options[key]));
    const offset = options.cursor ? Number(options.cursor) : 0;
    return copy({ items: filtered.slice(offset, offset + 50).map((f) => ({ ...f, events: null })), next_cursor: offset + 50 < filtered.length ? String(offset + 50) : null, counts: counts(items), run: run ?? null });
  },
  async finding(id: string): Promise<Finding> { return copy(get(id)); },
  async updateFinding(id: string, input: FindingPatch): Promise<Finding> {
    const finding = get(id);
    if (latest.get(finding.project_id) !== finding.validation_run_id || finding.version !== input.expected_version || !findingTransitions[finding.status].includes(input.status)) {
      throw new ApiError(409, { title: "Finding conflict", detail: "Reload the findings before retrying", status: 409 });
    }
    if ((input.comment?.length ?? 0) > 2000) throw new ApiError(422, { title: "Comment too long", status: 422 });
    const now = new Date().toISOString();
    finding.events ??= [];
    finding.events.push({ seq: finding.events.length + 1, event_type: "status_changed", from_status: finding.status, to_status: input.status, actor: "local", comment: input.comment ?? null, created_at: now });
    finding.status = input.status;
    finding.version++;
    finding.updated_at = now;
    return copy(finding);
  },
};
