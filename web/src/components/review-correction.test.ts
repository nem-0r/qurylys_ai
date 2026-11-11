// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import type { PendingReview } from "@/lib/api/review-types";
import type { ExtractedField } from "@/lib/api/types";
import { dictionaries } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { ReviewDecisionForm } from "./review-session";

const pending: PendingReview = {
  type: "finding_review", session_id: "s", evidence: [], model_suggestion: null,
  finding: { id: "f", subject_key: "key", rule_id: "synthetic", category: "requires_review", severity: "warning", explanation: "Synthetic amount", expected: null, actual: null, details: {}, affected_fields: ["total_amount"], affected_lines: [], document_id: "d", status: "open", version: 1, field_ids: ["amount"], field_seqs: { amount: 0 } },
  allowed_decisions: ["correct"], suggested_action: { decision: "confirm", source: "rule" }, progress: { decisions_made: 0, open_in_queue: 1 },
};
const field = { id: "amount", field_name: "total_amount", value_type: "decimal", current_value: "9007199254740993.02", review_seq: 0 } as ExtractedField;
const queryKey = ["review-fields", "p", "f", 1];
let host: HTMLDivElement, root: Root, client: QueryClient;
const submit = vi.fn();
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); }
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.spyOn(api, "documents").mockResolvedValue([{ id: "d" }] as Awaited<ReturnType<typeof api.documents>>);
  vi.spyOn(api, "fields").mockResolvedValue([field]);
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
  submit.mockReset();
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
it.each(["ru", "kk"] as const)("preserves correction draft and focus through a failed field refresh in %s", async (locale) => {
  const t = dictionaries[locale];
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ReviewDecisionForm, { pending, projectId: "p", busy: false, submit })))));
  await flush();
  const input = host.querySelector<HTMLInputElement>('input[name="value"]')!;
  const comment = host.querySelector<HTMLTextAreaElement>('textarea[name="comment"]')!;
  input.value = "9007199254740993.03"; comment.value = "Synthetic draft"; input.focus();
  vi.mocked(api.fields).mockRejectedValueOnce(new Error("Synthetic GET failure"));
  await act(async () => { await client.invalidateQueries({ queryKey }); }); await flush();
  expect(host.querySelector('input[name="value"]')).toBe(input);
  expect(input.isConnected).toBe(true); expect(input.value).toBe("9007199254740993.03");
  expect(document.activeElement).toBe(input); expect(comment.value).toBe("Synthetic draft");
  expect(host.textContent).toContain(t.analyzer.fieldsRefreshUncertain);
  expect(host.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
  await act(async () => { host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  expect(submit).not.toHaveBeenCalled();
  const retry = [...host.querySelectorAll("button")].find((button) => button.textContent === t.common.retry)!;
  let finishRead!: (value: ExtractedField[]) => void;
  vi.mocked(api.fields).mockReturnValueOnce(new Promise((resolve) => { finishRead = resolve; }));
  retry.focus(); await act(async () => retry.click()); await flush();
  expect(host.querySelector('input[name="value"]')).toBe(input);
  expect(host.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
  await act(async () => { host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  expect(submit).not.toHaveBeenCalled();
  await act(async () => finishRead([field])); await flush();
  expect(host.querySelector('input[name="value"]')).toBe(input);
  expect(input.value).toBe("9007199254740993.03"); expect(comment.value).toBe("Synthetic draft");
  expect(document.activeElement).toBe(host.querySelector("form"));
  expect(host.textContent).not.toContain(t.analyzer.fieldsRefreshUncertain);
  await act(async () => { host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  expect(submit).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ corrected_value: "9007199254740993.03", comment: "Synthetic draft" }), { documentId: "d", reviewSeq: 0 });
});

it.each((["ru", "kk"] as const).flatMap((locale) => ([401, 403, 404] as const).flatMap((status) => (["documents", "fields"] as const).map((endpoint) => ({ locale, status, endpoint })))))
("hides refused correction values through a failed retry: $locale $endpoint $status", async ({ locale, status, endpoint }) => {
  const t = dictionaries[locale];
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(ReviewDecisionForm, { pending, projectId: "p", busy: false, submit })))));
  await flush();
  expect(host.querySelector<HTMLInputElement>('input[name="value"]')!.value).toBe(field.current_value);
  vi.mocked(api[endpoint]).mockRejectedValueOnce(new ApiError(status, { status, title: "Synthetic refusal" }));
  await act(async () => { await client.invalidateQueries({ queryKey }); }); await flush();
  expect(host.querySelector('input[name="value"]')).toBeNull();
  expect(host.innerHTML).not.toContain(String(field.current_value));
  expect(host.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
  vi.mocked(api[endpoint]).mockRejectedValueOnce(new ApiError(503, { status: 503, title: "Synthetic retry failure" }));
  await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent === t.common.retry)!.click()); await flush();
  expect(host.querySelector('input[name="value"]')).toBeNull();
  expect(host.innerHTML).not.toContain(String(field.current_value));
  await act(async () => { host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  expect(submit).not.toHaveBeenCalled();
  await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent === t.common.retry)!.click()); await flush();
  expect(host.querySelector<HTMLInputElement>('input[name="value"]')!.value).toBe(field.current_value);
  expect(host.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(false);
});
