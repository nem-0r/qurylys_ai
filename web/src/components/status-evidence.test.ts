// @vitest-environment jsdom
/** Opt-in DOM evidence for environments where browser access is denied. No pixel QA. */
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";
import { JOB_STATUSES, type ExtractedField, type FindingsPage, type FindingStatus, type Job, type Project } from "@/lib/api/types";
import type { ResearchCall, RunProgress } from "@/lib/api/research-types";
import { LocalePreview } from "./i18n-provider";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { StatusBadge } from "./ui/badge";
import { StatusSummary } from "./ui/status-summary";
import { JOB_BADGES } from "@/lib/status";
import { Loading, Empty, ErrorState } from "./feedback";

vi.mock("./providers", () => ({ useWorkspace: () => ({ projectId: "synthetic", setProjectId: vi.fn() }) }));
import { ProjectWorkspace } from "./project-workspace";
import { FieldCard } from "./field-card";
import { ValidationResults } from "./validation-page";
import { RunDetail } from "./research-page";

const project: Project = { id: "synthetic", name: "Демонстрациялық құрылыс · Синтетический проект", description: "Synthetic UI fixtures only · Тек синтетикалық деректер", document_count: 8, allow_hosted_llm: false, created_at: "2026-11-04T00:00:00Z" };
const field: ExtractedField = { id: "field", field_name: "total_amount", value_type: "decimal", raw_value: "1160000.00", normalized_value: "1160000.00", current_value: "1160000.00", candidate_value: null, review_seq: 0, method: "rule", rule_id: "demo", uncalibrated_confidence: null, evidence_status: "located", evidence: [{ page_no: 1, page_width: 600, page_height: 800, bbox: [20, 20, 200, 50], text_span: "Договор / Шарт № SYN-01", source: "text" }], validation_status: "ok", reviews: [] };
const progress: RunProgress = { run_id: "synthetic-run", config_id: "synthetic-config", dataset_id: "synthetic-dataset", kind: "pilot", status: "in_progress", failure_reason: null, planned_calls: 12, by_status: { pending: 3, started: 1, terminal: 8 }, by_outcome: { ok: 4, invalid_json: 1, schema_error: 1, infra_failure: 2 }, cost_usd: "0.000000" };
const findings: FindingsPage = { next_cursor: null, counts: { total: 4, by_status: { open: 1, confirmed: 1, dismissed: 1, resolved_by_correction: 1 }, by_category: {}, by_severity: { error: 4 } }, run: { id: "synthetic-validation", project_id: project.id, status: "completed", rules_version: "demo.v1", counts: null, error: null, created_at: project.created_at, finished_at: project.created_at }, items: ["open", "confirmed", "dismissed", "resolved_by_correction"].map((status, i) => ({ id: `finding-${i}`, validation_run_id: "synthetic-validation", project_id: project.id, document_id: null, category: "arithmetic_mismatch", severity: "error", rule_id: "synthetic.decimal", subject_key: `demo-${i}`, explanation: "Синтетическое расхождение / Синтетикалық сәйкессіздік", expected: "1160000.00", actual: "1160001.00", details: {}, affected_fields: ["total_amount"], affected_lines: [], affected_field_ids: [], affected_boq_line_ids: [], evidence: [], provenance: "Decimal", status: status as FindingStatus, version: 1, previous_finding_id: null, created_at: project.created_at, updated_at: project.created_at, events: [] })) };

const artifacts: string[] = [];
const target = ".smoke/status-design";
function capture(name: string, theme: "light" | "dark", locale: Locale, child: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const documents = JOB_STATUSES.map((status, i) => {
    const id = `document-${i}`;
    const job = { id: `job-${i}`, document_id: id, status, cancel_requested: false, attempts: 1, error: null, finished_at: null } as Job;
    client.setQueryData(["jobs", id], [job]); client.setQueryData(["job", job.id], job);
    return { id, project_id: project.id, doc_type: i === 1 ? "future_doc_type" : "contract", language: i === 0 ? "unknown" : i % 2 ? "kk" : "ru", filename_original: `synthetic-${i + 1}.pdf` };
  });
  client.setQueryData(["project", project.id], project); client.setQueryData(["documents", project.id], documents);
  client.setQueryData(["research-progress", progress.run_id], progress);
  const calls: ResearchCall[] = Array.from({ length: 12 }, (_, i) => ({ id: `synthetic-call-${i}`, order_position: i, sample_ref: `SYN-${i}`, condition: "RU_STANDARD", repetition_index: i % 3, status: i < 3 ? "pending" : i === 3 ? "started" : "terminal", attempts: i < 3 ? 0 : 1, outcome: i < 4 ? null : i < 8 ? "ok" : i === 8 ? "invalid_json" : i === 9 ? "schema_error" : "infra_failure", failure_kind: null, finish_reason: null, error: null, raw_text: null }));
  client.setQueryData(["research-calls", progress.run_id], { pages: [{ items: calls, next_cursor: null }], pageParams: [null] });
  client.setQueryData(["research-matrix", progress.run_id], calls);
  const element = document.createElement("main");
  element.innerHTML = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, child)));
  expect(element.querySelector("h2, h3, .feedback")).not.toBeNull();
  expect(element.querySelector("script")).toBeNull();
  const fragment = element.innerHTML;
  if (process.env.WEB_STATUS_EVIDENCE === "true") {
    mkdirSync(target, { recursive: true });
    const path = `${target}/${name}-${locale}-${theme}.html`;
    const css = readFileSync("src/app/globals.css", "utf8").replace('@import "tailwindcss";', '');
    writeFileSync(path, `<!doctype html><html lang="${locale}" data-theme="${theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Synthetic DOM evidence: ${name}</title><style>${css}</style></head><body><div class="notice">DOM snapshot only · Synthetic fixtures · Browser access denied · No pixel/layout verification</div><main class="content" style="max-width:1280px">${fragment}</main></body></html>`);
    artifacts.push(path);
  }
  client.clear();
  return element;
}

describe.each(["light", "dark"] as const)("%s DOM status previews", (theme) => {
  it.each(["ru", "kk"] as const)("captures workspace, fields, validation, research and feedback in %s", (locale) => {
    const t = dictionaries[locale];
    const workspace = capture("workspace", theme, locale, createElement(ProjectWorkspace, { id: project.id }));
    expect(workspace.textContent).toContain(t.ui.documentStatuses);
    expect(workspace.querySelectorAll("tbody tr")).toHaveLength(8);
    expect(workspace.textContent).toContain(t.ui.unknownLanguage);
    expect(workspace.textContent).toContain(t.ui.unknownDocType);
    expect(workspace.textContent).not.toContain("future_doc_type");
    const compact = capture("compact-summary", theme, locale, createElement(StatusSummary, { label: t.ui.documentStatuses, items: JOB_STATUSES.map((status) => ({ key: status, count: status === "COMPLETED" ? 2 : 0, label: t.jobs[status], tone: JOB_BADGES[status].tone })) }));
    expect(compact.querySelectorAll("li")).toHaveLength(1);
    expect(compact.querySelectorAll(".status-segment")).toHaveLength(1);
    expect(compact.querySelector("button")?.textContent).toBe(t.ui.showAllStatuses);
    const fields = capture("analyzer-fields", theme, locale, createElement("section", null,
      createElement("h2", null, t.analyzer.fields),
      ...(["rule", "ocr", "llm", "vlm"] as const).map((method, i) => createElement(FieldCard, { key: method, field: { ...field, id: method, method, evidence_status: i % 2 ? "unlocated" : "located", evidence: i % 2 ? [] : field.evidence, validation_status: (["ok", "unchecked", "warning", "error"] as const)[i] }, documentId: "synthetic", active: false, onSource: () => {} })),
      createElement(FieldCard, { field: { ...field, id: "missing", current_value: null, normalized_value: null, raw_value: null, method: "rule", evidence_status: "not_applicable", evidence: [], validation_status: "unchecked" }, documentId: "synthetic", active: false, onSource: () => {} })));
    expect(fields.textContent).toContain(t.ui.evidenceLocated); expect(fields.textContent).toContain(t.ui.evidenceUnlocated);
    const validation = capture("validation", theme, locale, createElement(ValidationResults, { data: findings }));
    expect(validation.querySelectorAll(".finding")).toHaveLength(4);
    const research = capture("research", theme, locale, createElement(RunDetail, { id: progress.run_id, repetitions: 3, configId: progress.config_id, onChange: async () => {} }));
    expect(research.textContent).toContain(t.ui.callOk);
    const feedback = capture("feedback", theme, locale, createElement("section", null, createElement(StatusBadge, { tone: "muted" }, t.jobs.CANCELLED), createElement(Loading), createElement(Empty, { title: t.projects.documentsEmpty }), createElement(ErrorState, { retry: () => {} })));
    expect(feedback.textContent).toContain(t.common.retry);
    if (process.env.WEB_STATUS_EVIDENCE === "true") writeFileSync(`${target}/manifest.json`, JSON.stringify({ evidence: "jsdom DOM serialization of actual React components, synthetic fixtures, no screenshot or pixel verification", themes: ["light", "dark"], locales: ["ru", "kk"], artifacts }, null, 2));
  });
});
