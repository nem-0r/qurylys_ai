import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dictionaries, type Locale } from "@/lib/locale-store";
import type { ExtractedField, FindingsPage, Project } from "@/lib/api/types";
import type { ResearchAnalysis } from "@/lib/api/research-types";
import type { PendingReview, ReviewSession } from "@/lib/api/review-types";
import { line, pages } from "@/lib/boq-test-fixture";
import { ApiError, USE_MOCKS } from "@/lib/api/client";
import { apiErrorCopy } from "@/lib/api-error-copy";
import { LocalePreview } from "./i18n-provider";

const project: Project = { id: "p", name: "Синтетический проект <script>", description: "Original project description", document_count: 0, created_at: "2026-01-01", allow_hosted_llm: false };
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), useSearchParams: () => new URLSearchParams(), usePathname: () => "/settings" }));
vi.mock("./providers", () => ({ useWorkspace: () => ({ projectId: "p", projects: [project], setProjectId: vi.fn(), refetch: vi.fn(), isPending: false, isError: false }) }));
import { Shell } from "./shell";
import { DashboardPage } from "./dashboard-page";
import { ProjectsPage } from "./projects-page";
import { ProjectWorkspace } from "./project-workspace";
import { AnalyzerPage } from "./analyzer-page";
import { AssistantPage } from "./assistant-page";
import { ValidationPage, ValidationResults } from "./validation-page";
import { ReviewDecisionForm, ReviewSessionSummary, ReviewSessionsPage } from "./review-session";
import { ResearchPage } from "./research-page";
import { ResearchAnalysisResults } from "./research-analysis";
import { FieldCard } from "./field-card";
import { FieldValueInputs } from "./field-value-inputs";
import { BoqLineCard } from "./boq-lines";
import { JobStatusPanel } from "./job-progress";
import { ApiProblem } from "./api-problem";
import { LocaleSelect } from "./locale-select";
import SettingsPage from "@/app/settings/page";
import NotFound from "@/app/not-found";
import { mockApi } from "@/lib/api/mocks";

const clients: QueryClient[] = [];
afterEach(() => { clients.forEach((client) => client.clear()); clients.length = 0; });
function render(locale: Locale, child: ReactNode, seed?: (client: QueryClient) => void) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  clients.push(client);
  client.setQueryData(["project", "p"], project);
  client.setQueryData(["documents", "p"], []);
  client.setQueryData(["experiments"], []);
  seed?.(client);
  return renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, child)));
}
const field: ExtractedField = {
  id: "amount", field_name: "total_amount", value_type: "decimal", current_value: "9007199254740993.000000001", normalized_value: "9007199254740993.000000001",
  raw_value: "9007199254740993.000000001", candidate_value: null, review_seq: 7, method: "rule", rule_id: "rule.v1", uncalibrated_confidence: null,
  evidence_status: "located", evidence: [{ page_no: 1, bbox: [10, 20, 30, 40], page_width: 600, page_height: 800, text_span: "Неизменённый источник <script>", source: "text" }],
  validation_status: "unchecked", reviews: [],
};
const validation: FindingsPage = { run: null, items: [], next_cursor: null, counts: { total: 0, by_status: {}, by_category: {}, by_severity: {} } };

describe.each(["ru", "kk"] as const)("%s interface workflows", (locale) => {
  const t = dictionaries[locale];
  it.each([
    ["dashboard", createElement(DashboardPage), t.dashboard.title],
    ["projects", createElement(ProjectsPage), t.projects.title],
    ["workspace", createElement(ProjectWorkspace, { id: "p" }), t.projects.upload],
    ["analyzer", createElement(AnalyzerPage), t.analyzer.title],
    ["validation", createElement(ValidationPage), t.validation.title],
    ["review sessions", createElement(ReviewSessionsPage), t.reviewSession.title],
    ["assistant", createElement(AssistantPage), t.assistant.title],
    ["research", createElement(ResearchPage), t.research.title],
    ["settings", createElement(SettingsPage), t.settings.title],
    ["not found", createElement(NotFound), t.common.notFound],
  ])("renders translated %s screen controls", (_name, child, expected) => {
    const html = render(locale, child, (client) => client.setQueryData(["findings", "p", "list"], validation));
    expect(html).toContain(expected);
    expect(html).not.toContain("<script>");
  });
  it("renders project card/table dates as dd.mm.yyyy and retains ISO attributes", () => {
    const html = render(locale, createElement(ProjectsPage));
    expect(html).toContain('<time dateTime="2026-01-01" title="2026-01-01">01.01.2026</time>');
    expect(html.replace(/<[^>]*>/g, "")).not.toContain("2026-01-01");
  });
  it("labels native language controls and keeps language names readable in both locales", () => {
    const html = render(locale, createElement(LocaleSelect, { compact: true }));
    expect(html).toContain(t.settings.locale);
    expect(html).toMatch(/<label[^>]*for="([^"]+)"/);
    expect(html).toContain(`<option value="${locale}" lang="${locale}" selected="">`);
    expect(html).toContain('lang="ru"'); expect(html).toContain('lang="kk"');
  });
  it("translates shell navigation, skip link and project controls without translating stored project data", () => {
    const html = render(locale, createElement(Shell, null, "CONTENT"));
    for (const label of [t.nav.dashboard, t.nav.projects, t.nav.analyzer, t.nav.validation, t.nav.assistant, t.nav.research, t.common.skip, t.common.selectProject]) expect(html).toContain(label);
    expect(html).toContain("Синтетический проект &lt;script&gt;");
    if (USE_MOCKS) expect(html).toContain(t.demo);
    expect(html).toContain('href="#main"'); expect(html).toContain('id="main"');
    expect(html).toContain(`class="avatar" role="img" aria-label="${t.common.local}"`);
  });
  it("translates field controls while preserving exact decimals and evidence", () => {
    const original = structuredClone(field);
    const html = render(locale, createElement(FieldCard, { field, documentId: "d", active: false, onSource: () => {} }));
    for (const label of [t.fields.total_amount, t.ui.unchecked, t.analyzer.approve, t.ui.reject, t.analyzer.edit, t.analyzer.source]) expect(html).toContain(label);
    expect(html).toContain("9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,000000001");
    expect(html).toContain("Неизменённый источник &lt;script&gt;");
    expect(field).toEqual(original);
  });
  it("translates structured inputs while preserving backend names, enum values and legal forms", () => {
    const html = render(locale, createElement(FieldValueInputs, { type: "deadline", value: '{"kind":"duration","amount":90,"unit":"calendar_day"}' }));
    expect(html).toContain(t.ui.deadlineKind); expect(html).toContain(t.ui.durationUnit);
    expect(html).toContain('name="structure" value="duration"'); expect(html).toContain('value="calendar_day" selected=""');
    expect(html).toContain(locale === "kk" ? "күнтізбелік күн" : "календарных дней");
    const party = render(locale, createElement(FieldValueInputs, { type: "party", value: '{"legal_form":"ТОО","name":"Исходное имя"}' }));
    expect(party).toContain(t.ui.legalForm); expect(party).toContain('value="ТОО" selected=""'); expect(party).toContain('value="Исходное имя"');
  });
  it("translates BoQ labels and parse flags while keeping source text, exact values and coordinates", () => {
    const html = render(locale, createElement(BoqLineCard, { line, pages, onSource: () => {} }));
    expect(html).toContain(t.boq.unit_price); expect(html).toContain(t.boq.unparseable); expect(html).toContain(t.boq.rowSource);
    expect(html).toContain("Құрылыс &lt;script&gt;"); expect(html).toContain("Раздел 1");
  });
  it("translates active-job status and cancellation feedback without inventing completion", () => {
    const html = render(locale, createElement(JobStatusPanel, { job: { id: "job", document_id: "d", scope: "document", kind: "process", status: "PROCESSING", cancel_requested: true, attempts: 1, error: null, stage_timings: null, created_at: "2026-01-01", finished_at: null }, cancelling: false, onCancel: () => {} }));
    expect(html).toContain(t.jobs.PROCESSING); expect(html).toContain(t.jobs.cancelRequested); expect(html).not.toContain(t.jobs.COMPLETED);
  });
  it("distinguishes never-run validation from a successful check in the selected language", () => {
    expect(render(locale, createElement(ValidationResults, { data: validation }))).toContain(t.validation.notRun);
    expect(render(locale, createElement(ValidationResults, { data: validation }))).not.toContain(t.validation.noFindings);
  });
  it("translates checkpoint version errors and does not enable unsafe correction", () => {
    const pending: PendingReview = { type: "finding_review", session_id: "s", finding: { id: "f", subject_key: "k", rule_id: "r", category: "requires_review", severity: "warning", explanation: "Original finding", expected: null, actual: null, details: {}, affected_fields: ["total_amount"], affected_lines: [], document_id: "d", status: "open", version: 1, field_ids: ["amount"], field_seqs: { amount: 6 } }, evidence: [], model_suggestion: null, allowed_decisions: ["correct"], suggested_action: { decision: "confirm", source: "rule" }, progress: { decisions_made: 0, open_in_queue: 1 } };
    const html = render(locale, createElement(ReviewDecisionForm, { pending, projectId: "p", busy: false, submit: () => {} }), (client) => client.setQueryData(["review-fields", "p", "f", 1], [{ ...field, documentId: "d" }]));
    expect(html).toContain(t.reviewSession.correctionSnapshotChanged); expect(html).toContain('type="submit" disabled'); expect(html).toContain("Original finding");
  });
  it("translates incomplete session summaries while retaining source-language history", () => {
    const session: ReviewSession = { session_id: "s", project_id: "p", status: "stalled", progress: { iteration: 1, decisions_made: 0, decisions_applied: 0, open_in_queue: 1, validation_status: "completed" }, pending: null, history: [], report: null };
    const html = render(locale, createElement(ReviewSessionSummary, { session }));
    expect(html).toContain(t.reviewSession.statuses.stalled); expect(html).toContain(t.reviewSession.stalled);
  });
  it("translates request guidance without leaking raw server problems", () => {
    const html = render(locale, createElement(ApiProblem, { error: new ApiError(413, { status: 413, title: "Original server problem" }) }));
    expect(html).toContain(apiErrorCopy({ status: 413, title: "Original server problem" }, locale)); expect(html).not.toContain("Original server problem");
  });
  it("keeps pilot analysis non-confirmatory with unchanged exported numbers, conditions and JSON", () => {
    const analysis: ResearchAnalysis = { run_id: "r", analysis_run_ids: ["a"], label: "Original pilot label", is_pilot: true, scoring_version: "v1", analysis_plan_sha256: "hash", code_commit: null, created_at: "2026-11-04", variants: ["ALL"], condition_accuracy: [{ analysis_variant: "ALL", doc_type: "contract", condition: "KZ_VARIANT", field_name: "__macro__", n_docs: "2", accuracy: "0.123456789012", ci_low: "0", ci_high: "1" }], contrasts: [] };
    const original = structuredClone(analysis), html = render(locale, createElement(ResearchAnalysisResults, { analysis }));
    expect(html).toContain(t.ui.pilotHint); expect(html).toContain(t.ui.analysisField); expect(html).toContain(t.ui.contracts);
    expect(html).toContain("0.123456789012"); expect(html).toContain("KZ_VARIANT"); expect(html).toContain("Original pilot label"); expect(analysis).toEqual(original);
  });
  it("renders the actual synthetic mock DTO with localized controls and preserves fixture data", async () => {
    const documents = await mockApi.documents("demo-project");
    const contract = documents.find((document) => document.id === "demo-contract")!;
    const fields = await mockApi.fields(contract.id);
    const initial = JSON.stringify({ contract, fields });
    const html = render(locale, createElement(FieldCard, { field: fields[0], documentId: contract.id, active: false, onSource: () => {} }));
    expect(html).toContain(t.fields.contract_number); expect(html).toContain("DEMO-001");
    expect(html).toContain(t.analyzer.source); expect(JSON.stringify({ contract, fields })).toBe(initial);
    expect(await mockApi.document(contract.id)).toEqual(contract);
  });
});
