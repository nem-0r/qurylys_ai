import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { PendingReview, ReviewSession } from "@/lib/api/review-types";
import { ReviewDecisionForm, ReviewSessionSummary, ReviewSuggestion, startingPollDelay } from "./review-session";
import { ru } from "@/lib/i18n";
import { LocalePreview } from "./i18n-provider";
import { apiErrorCopy } from "@/lib/api-error-copy";

const base: ReviewSession = {
  session_id: "s", project_id: "p", status: "pending_decision", pending: null, report: null, history: [],
  progress: { iteration: 1, decisions_made: 0, decisions_applied: 0, open_in_queue: 2, validation_status: "completed" },
};
const report = { session_id: "s", project_id: "p", generated_at: "2026-01-01", validation_run_id: "v", validation_status: "completed", complete: true, truncated: false, counts: { total: 2, by_status: { confirmed: 1, open: 1 }, by_category: {} }, decision_counts: {}, decisions: [], remaining_open: [{ id: "f", subject_key: "k", rule_id: "r", category: "missing", severity: "info" }], model_assisted_suggestions: [], notes: [] };
const render = (session: ReviewSession) => renderToStaticMarkup(createElement(ReviewSessionSummary, { session }));
describe("review session presentation", () => {
  it("explains checkpoint recovery instead of declaring a resumable session unavailable", () => {
    const html = render({ ...base, status: "stalled", resumable: true });
    expect(html).toContain("можно восстановить");
    expect(html).not.toContain("Продолжение такой сессии через API недоступно");
  });
  it.each([["ru", "Детерминированные проверки"], ["kk", "Детерминделген тексерулер"]] as const)("shows localized stage and indeterminate progress while starting (%s)", (locale, label) => {
    const session: ReviewSession = { ...base, status: "starting", progress: { ...base.progress, stage: "run_deterministic_checks" } };
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ReviewSessionSummary, { session })));
    expect(html).toContain(label);
    expect(html).toContain("<progress");
    expect(html).not.toContain("value=");
  });
  it("shows a localized failure and recovery hint for failed resumable sessions", () => {
    const html = render({ ...base, status: "failed", error: "boom", resumable: true });
    expect(html).not.toContain("boom");
    expect(html).toContain("Сервер не смог завершить запуск сессии.");
    expect(html).toContain("можно восстановить");
  });
  it("backs off polling from 1 s to 3 s", () => {
    expect([0, 1, 2, 3, 4, 10].map(startingPollDelay)).toEqual([1000, 1500, 2000, 2500, 3000, 3000]);
  });
  it.each(["ru", "kk"] as const)("localizes saved decision failures in %s", (locale) => {
    const session: ReviewSession = { ...base, history: [{ seq: 1, finding_id: "f", subject_key: "k", rule_id: "r", category: "missing", decision: "confirm", actor: "local", decided_at: "2026-11-04T00:00:00Z", comment: null, corrected_value: null, outcome: "rejected", problem: { status: 409, slug: "finding-conflict", detail: "Raw English server detail" }, model_suggestion_shown: false }] };
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ReviewSessionSummary, { session })));
    expect(html).toContain(apiErrorCopy({status:409,title:"",type:"urn:qurylys:finding-conflict"}, locale));
    expect(html).not.toContain("Raw English server detail");
    expect(html).toContain("04.11.2026");
  });
  it("distinguishes waiting, stalled and completed reports without a clean-project claim", () => {
    expect(render(base)).toContain("Ожидает решения");
    expect(render(base)).toContain("Решений пока нет");
    expect(render({ ...base, status: "stalled" })).toContain("Продолжение такой сессии через API недоступно");
    const html = render({ ...base, status: "completed", report });
    expect(html).toContain("Подтверждённые замечания"); expect(html).toContain("Открытых замечаний в отчёте: 1");
    expect(html).not.toContain("замечаний нет");
  });
  it.each([{ complete: false }, { truncated: true }, { validation_status: "failed" }])("shows incomplete results for %o", (change) => {
    const html = render({ ...base, status: "completed", report: { ...report, ...change } });
    expect(html).toContain("Проверка неполная");
    expect(html).not.toContain("Обход очереди завершён");
  });
  it("renders applied/rejected history and original correction strings as escaped text", () => {
    const html = render({ ...base, history: [{ seq: 1, finding_id: "f", subject_key: "k", rule_id: "r", category: "missing", decision: "correct", actor: "local", decided_at: "2026-01-01T00:00:00Z", comment: "<script>note</script>", corrected_value: "9007199254740993.02", outcome: "rejected", problem: { status: 409, slug: "conflict", detail: "Changed" }, model_suggestion_shown: false }] });
    expect(html).toContain("Отклонено сервером"); expect(html).toContain("9007199254740993.02");
    expect(html).not.toContain("Changed"); expect(html).not.toContain("<script>");
  });
  it("labels advisory model text, strips reasoning, escapes content and links actual evidence", () => {
    const html = renderToStaticMarkup(createElement(ReviewSuggestion, { suggestion: { label: "model_assisted", applied: false, status: "ok", model: "test", text: "<think>hidden</think>Check <script> [E1]", citations: [{ ref: "E1", document_id: "doc/a", page_no: 2, bbox: [10, 20, 30, 40], label: null, text: null, page_width: 600, page_height: 800 }] } }));
    expect(html).toContain("автоматически не применяется"); expect(html).not.toContain("hidden");
    expect(html).not.toContain("<script>"); expect(html).toContain("document=doc%2Fa");
    expect(html).toContain("page=2"); expect(html).toContain("bbox=10%2C20%2C30%2C40");
  });
  it("also removes reasoning tags from the report JSON display without mutating the server snapshot", () => {
    const suggestion = { subject_key: "s", label: "model_assisted" as const, status: "ok", model: "test", applied: false as const, text: "<think>private-reasoning</think>Public suggestion" };
    const html = render({ ...base, status: "completed", report: { ...report, model_assisted_suggestions: [suggestion] } });
    expect(html).not.toContain("private-reasoning");
    expect(html).toContain("Public suggestion");
    expect(suggestion.text).toContain("private-reasoning");
  });
});

describe("checkpoint-bound correction form", () => {
  function form(field_seqs: Record<string, number> | undefined, review_seq: number, busy = false) {
    const pending: PendingReview = {
      type: "finding_review", session_id: "s", evidence: [], model_suggestion: null,
      finding: { id: "f", subject_key: "key", rule_id: "rule", category: "requires_review", severity: "warning", explanation: "Review synthetic amount", expected: null, actual: null, details: {}, affected_fields: ["total_amount"], affected_lines: [], document_id: "d", status: "open", version: 1, field_ids: ["amount"], field_seqs },
      allowed_decisions: ["correct"], suggested_action: { decision: "confirm", source: "rule" }, progress: { decisions_made: 0, open_in_queue: 1 },
    };
    const client = new QueryClient();
    client.setQueryData(["review-fields", "p", "f", 1], [{ id: "amount", field_name: "total_amount", documentId: "d", value_type: "decimal", current_value: "9007199254740993.02", review_seq }]);
    const html = renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(ReviewDecisionForm, { pending, projectId: "p", busy, submit: () => {} })));
    client.clear();
    return html;
  }
  it.each([0, 7])("shows the real editable value when checkpoint and field sequence are both %i", (seq) => {
    const html = form({ amount: seq }, seq);
    expect(html).toContain('value="9007199254740993.02"');
    // staleTime=0 schedules a freshness read; submission waits for it in the browser.
    expect(html).toContain('type="submit" disabled');
    expect(html).not.toContain(ru.reviewSession.correctionSnapshotChanged);
    expect(html).not.toContain(ru.reviewSession.correctionSnapshotUnavailable);
  });
  it("blocks an intervening field review and explains recovery", () => {
    const html = form({ amount: 0 }, 1);
    expect(html).toContain(ru.reviewSession.correctionSnapshotChanged);
    expect(html).toContain('type="submit" disabled');
    expect(html).not.toContain('name="value"');
  });
  it.each([undefined, {}])("keeps older sessions readable but disables corrections without a checkpoint: %o", (seqs) => {
    const html = form(seqs, 0);
    expect(html).toContain(ru.reviewSession.correctionSnapshotUnavailable);
    expect(html).toContain('type="submit" disabled');
    expect(html).toContain("Review synthetic amount");
  });
  it("disables the whole form during a resume or session refetch", () => {
    expect(form({ amount: 0 }, 0, true)).toContain('<fieldset disabled="">');
  });
});


describe.each(["ru", "kk"] as const)("%s large review progress", (locale) => {
  it("groups all three progress counters without rounding their integer values", () => {
    const session = { ...base, progress: { ...base.progress, decisions_made: 10283, decisions_applied: 1000, open_in_queue: 7229 } };
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ReviewSessionSummary, { session })));
    const counters = [...html.matchAll(/<dd>([^<]*)<\/dd>/g)].slice(0, 3).map((match) => match[1]);
    expect(counters).toEqual(["10\u00a0283", "1\u00a0000", "7\u00a0229"]);
    expect(session.progress).toMatchObject({ decisions_made: 10283, decisions_applied: 1000, open_in_queue: 7229 });
  });
});


describe.each(["ru", "kk"] as const)("%s failed session diagnostics", (locale) => {
  it.each(["could not enqueue the background start", "RuntimeError: synthetic private diagnostic", "model-unavailable", null, ""])("explains failure without rendering arbitrary diagnostic %j", (error) => {
    const session: ReviewSession = { ...base, status: "failed", error, resumable: false };
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ReviewSessionSummary, { session })));
    expect(html).toContain(locale === "kk" ? "Сервер сессияны іске қосуды аяқтай алмады. Сессияның күйін жаңартыңыз." : "Сервер не смог завершить запуск сессии. Обновите состояние сессии.");
    if (error) expect(html).not.toContain(error);
    expect(html).not.toContain(locale === "kk" ? "сақталған бақылау нүктесінен қалпына келтіруге болады" : "можно восстановить с сохранённой контрольной точки");
    expect(session.error).toBe(error);
  });
});
