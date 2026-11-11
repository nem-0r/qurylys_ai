// @vitest-environment jsdom
import { apiErrorCopy } from "@/lib/api-error-copy";
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import type { ExtractedField, Finding, FindingsPage, Review } from "@/lib/api/types";
import { findingCopy, findingRuleLabel } from "@/lib/finding-copy";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";
import { FieldCard } from "./field-card";

const original: ExtractedField = {
  id: "field-a", field_name: "total_amount", value_type: "decimal",
  current_value: "9007199254740993.01", normalized_value: "9007199254740993.01",
  raw_value: "9007199254740993.01", candidate_value: null, review_seq: 7,
  method: "rule", rule_id: "synthetic", uncalibrated_confidence: null,
  evidence_status: "not_found", evidence: [], validation_status: "unchecked", reviews: [],
};
const receipt = { id: "review-a", seq: 8 } as Review;
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
let root: Root, container: HTMLDivElement, client: QueryClient;
let review: MockInstance<typeof api.review>;
async function show(field = original, documentId = "doc-a", locale: Locale = "ru", projectId?: string, reviewBlocked = false) {
  await act(async () => root.render(createElement(LocalePreview, { locale },
    createElement(QueryClientProvider, { client }, createElement(FieldCard, { field, documentId, projectId, reviewBlocked, active: false, onSource: () => {} })))));
}
function button(text: string) {
  const found = [...document.querySelectorAll<HTMLButtonElement>("button")].find((node) => node.textContent === text);
  if (!found) throw new Error(`Missing button: ${text}`);
  return found;
}
async function click(text: string) { await act(async () => button(text).click()); }
function input() { return document.querySelector<HTMLInputElement>('input[name="value"]')!; }
function submit() { document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); }); }
async function edit() { await click(dictionaries.ru.analyzer.edit); input().value = "9007199254740993.02"; }
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("FormData", window.FormData);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  review = vi.spyOn(api, "review").mockResolvedValue(receipt);
  container = document.createElement("div"); document.body.append(container); root = createRoot(container);
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); container.remove();
  vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe("Analyzer field decision lifecycle", () => {
  it.each(["ru", "kk"] as const)("shows localized extraction flag badges in %s", async (locale) => {
    await show({ ...original, flags: ["ocr_low_quality", "amount_words_mismatch", "match:fuzzy"] }, "doc-a", locale);
    const text = container.querySelector(".field-statuses")!.textContent!;
    const ru = ["Низкое качество скана — проверьте по оригиналу", "Сумма прописью не совпадает с цифрами", "Найдено с учётом ошибок OCR"];
    if (locale === "ru") ru.forEach((s) => expect(text).toContain(s));
    else { expect(text).toContain("төмен"); ru.forEach((s) => expect(text).not.toContain(s)); }
    await show({ ...original, flags: [] }, "doc-a", locale);
    expect(container.querySelector(".field-statuses")!.textContent).not.toContain("OCR");
  });
  it.each(["ru", "kk"] as const)("keeps corrected review and warning/error validation chips prominent in %s", async (locale) => {
    for (const status of ["warning", "error", "ok", "unchecked"] as const) {
      await show({ ...original, validation_status: status, reviews: [{ ...receipt, action: "correct" }] }, "doc-a", locale);
      const heading = container.querySelector(".field-heading")!;
      expect(heading.textContent).toContain(dictionaries[locale].analyzer.corrected);
      expect(heading.querySelector(".badge-info")).not.toBeNull();
      const tone = { warning: "warning", error: "danger", ok: "success", unchecked: "neutral" }[status];
      const badge = heading.querySelector(`.badge-${tone}`)!;
      expect(badge).not.toBeNull();
      expect(badge.querySelector("svg")).not.toBeNull();
    }
  });
  it.each(["ru", "kk"] as const)("lists all linked reasons by field ID, including cross-document findings, in %s", async (locale) => {
    const finding = {
      id: "compare/a", project_id: "project/a", document_id: "another-document",
      rule_id: "compare.contract_boq_total.v1", explanation: "Backend comparison", details: {},
      affected_field_ids: [original.id], severity: "warning", status: "open",
    } as Finding;
    const second = { ...finding, id: "second", rule_id: "future.rule.v1", explanation: "Specific reason <script>" };
    const findings = vi.spyOn(api, "findings").mockResolvedValue({ items: [finding, second,
      { ...finding, id: "unrelated", affected_field_ids: ["other-field"], affected_fields: [original.field_name] },
    ] } as FindingsPage);
    await show({ ...original, validation_status: "warning", reviews: [{ ...receipt, action: "correct" }] }, "doc-a", locale, "project/a");
    await flush();
    expect(findings).toHaveBeenCalledWith("project/a", expect.any(AbortSignal));
    const reasons = container.querySelector(".field-validation-reasons")!;
    expect(reasons.querySelectorAll("li")).toHaveLength(2);
    expect(reasons.textContent).toContain(findingRuleLabel(finding.rule_id, locale));
    expect(reasons.textContent).toContain(findingCopy(finding, locale).text);
    expect(reasons.textContent).toContain(second.explanation);
    expect(reasons.querySelector("script")).toBeNull();
    const params = new URL(reasons.querySelector("a")!.href).searchParams;
    expect(params.get("project")).toBe("project/a");
    expect(params.get("finding")).toBe("compare/a");
    await show({ ...original, validation_status: "ok" }, "doc-a", locale, "project/a");
    expect(container.querySelector(".field-validation-reasons")).toBeNull();
  });
  it("shows a retryable findings error and an explicit empty reason instead of inventing a cause", async () => {
    const findings = vi.spyOn(api, "findings").mockRejectedValue(new Error("offline"));
    await show({ ...original, validation_status: "error" }, "doc-a", "ru", "p"); await flush();
    expect(container.querySelector(".field-validation-reasons .feedback.error")).not.toBeNull();
    findings.mockResolvedValue({ items: [] } as unknown as FindingsPage);
    await act(async () => { await client.refetchQueries({ queryKey: ["findings", "p"] }); }); await flush();
    expect(container.querySelector(".field-validation-reasons")?.textContent).toContain("Связанное с этим полем замечание не найдено");
  });
  it.each(["approve", "correct", "reject"] as const)("places the latest %s decision in the card heading", async (action) => {
    await show({ ...original, current_value: action === "reject" ? null : original.current_value, reviews: [{ ...receipt, action }] });
    const t = dictionaries.ru;
    const label = action === "approve" ? t.analyzer.approved : action === "correct" ? t.analyzer.corrected : t.ui.rejected;
    expect(container.querySelector(".field-heading")?.textContent).toContain(label);
    expect(container.querySelector(".field-heading")?.textContent).toContain(t.ui.unchecked);
    if (action === "reject") expect(container.querySelector(".field-value")?.textContent).toBe(t.ui.rejected);
  });
  it.each(["ru", "kk"] as const)("disables a previously approved field in %s while keeping correction/rejection available", async (locale) => {
    await show({ ...original, reviews: [{ ...receipt, action: "approve" }] }, "doc-a", locale);
    expect(button(dictionaries[locale].analyzer.approved).disabled).toBe(true);
    await click(dictionaries[locale].analyzer.approved); await flush();
    expect(review).not.toHaveBeenCalled();
    expect(button(dictionaries[locale].analyzer.edit).disabled).toBe(false);
    expect(button(dictionaries[locale].ui.reject).disabled).toBe(false);
  });
  it("uses the latest action rather than an earlier approval", async () => {
    await show({ ...original, reviews: [{ ...receipt, id: "old", action: "approve" }, { ...receipt, action: "correct" }] });
    await click(dictionaries.ru.analyzer.approve); await flush();
    expect(review).toHaveBeenCalledExactlyOnceWith("doc-a", "field-a", { action: "approve", expected_seq: 7 });
  });
  it("keeps a correction draft when a newer review arrives and blocks saving it", async () => {
    await show(); await edit();
    await show({ ...original, review_seq: 8, current_value: "100" });
    expect(input().value).toBe("9007199254740993.02");
    expect(button(dictionaries.ru.common.save).disabled).toBe(true);
    expect(document.querySelector('[role="alert"]')).not.toBeNull();
    await act(async () => submit()); await flush();
    expect(review).not.toHaveBeenCalled();
  });
  it("requires closing and reopening the editor to accept the latest displayed version", async () => {
    await show(); await edit(); await show({ ...original, review_seq: 8, current_value: "100" });
    await click(dictionaries.ru.common.cancel); await click(dictionaries.ru.analyzer.edit);
    expect(input().value).toBe("100"); input().value = "101";
    await act(async () => submit()); await flush();
    expect(review).toHaveBeenCalledExactlyOnceWith("doc-a", "field-a", expect.objectContaining({ action: "correct", expected_seq: 8, value: "101" }));
  });
  it.each(["ru", "kk"] as const)("retains exact draft, reason and comment across equivalent refresh and %s locale", async (locale) => {
    await show(); await edit();
    document.querySelector<HTMLSelectElement>('select[name="reason_code"]')!.value = "ocr_error";
    document.querySelector<HTMLTextAreaElement>("textarea")!.value = "Synthetic review";
    await show({ ...original, evidence: [] }, "doc-a", locale);
    expect(input().value).toBe("9007199254740993.02");
    await act(async () => submit()); await flush();
    expect(review).toHaveBeenCalledExactlyOnceWith("doc-a", "field-a", { action: "correct", expected_seq: 7, value: "9007199254740993.02", reason_code: "ocr_error", comment: "Synthetic review" });
  });
  it("blocks a changed value/type even if its sequence has not advanced", async () => {
    await show(); await edit(); await show({ ...original, value_type: "currency", current_value: "KZT" });
    expect(input().value).toBe("9007199254740993.02");
    expect(input().type).toBe("text");
    await act(async () => submit()); await flush(); expect(review).not.toHaveBeenCalled();
  });
  it("accepts only one rapid submit before React renders pending state", async () => {
    const response = deferred<Review>(); review.mockReturnValue(response.promise);
    await show(); await edit(); await act(async () => { submit(); submit(); }); await flush();
    expect(review).toHaveBeenCalledTimes(1);
    expect(button(dictionaries.ru.analyzer.edit).disabled).toBe(true);
    expect(input().matches(":disabled")).toBe(true);
    await act(async () => response.resolve(receipt)); await flush();
  });
  it("prevents rapid approve/reject actions from issuing competing requests", async () => {
    const response = deferred<Review>(); review.mockReturnValue(response.promise);
    await show(); await act(async () => { button(dictionaries.ru.analyzer.approve).click(); button(dictionaries.ru.ui.reject).click(); }); await flush();
    expect(review).toHaveBeenCalledExactlyOnceWith("doc-a", "field-a", { action: "approve", expected_seq: 7 });
    await act(async () => response.resolve(receipt)); await flush();
  });
  it("cannot reopen or reset a pending correction after closing its dialog", async () => {
    const response = deferred<Review>(); review.mockReturnValue(response.promise);
    await show(); await edit(); await act(async () => submit()); await flush();
    await click(dictionaries.ru.common.cancel); await click(dictionaries.ru.analyzer.edit);
    expect(document.querySelector("form")).toBeNull();
    expect(button(dictionaries.ru.analyzer.edit).disabled).toBe(true);
    await act(async () => response.resolve(receipt)); await flush();
    await click(dictionaries.ru.analyzer.edit); expect(document.querySelector("form")).not.toBeNull();
  });
  it.each(["document", "field"])("isolates a pending review across %s navigation and refreshes its original cache", async (kind) => {
    const response = deferred<Review>(); review.mockReturnValueOnce(response.promise);
    const invalidations = vi.spyOn(client, "invalidateQueries");
    await show(); await edit(); await act(async () => submit()); await flush();
    await show({ ...original, id: kind === "field" ? "field-b" : original.id }, kind === "document" ? "doc-b" : "doc-a");
    expect(document.querySelector("form")).toBeNull();
    await click(dictionaries.ru.analyzer.edit);
    input().value = "555";
    await act(async () => response.resolve(receipt)); await flush();
    expect(input()?.value).toBe("555");
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["fields", "doc-a"] });
    expect(invalidations).not.toHaveBeenCalledWith({ queryKey: ["fields", "doc-b"] });
  });
  it("keeps a rejected correction draft while refreshing a 409 and never rebases it", async () => {
    const response = deferred<Review>(); review.mockReturnValueOnce(response.promise);
    const invalidations = vi.spyOn(client, "invalidateQueries");
    await show(); await edit(); await act(async () => submit()); await flush();
    await act(async () => response.reject(new ApiError(409, { status: 409, title: "Review conflict" }))); await flush();
    await show({ ...original, review_seq: 8, current_value: "100" });
    expect(input().value).toBe("9007199254740993.02");
    expect(button(dictionaries.ru.common.save).disabled).toBe(true);
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["fields", "doc-a"] });
    expect(review).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("blocks a server conflict in %s even if the refresh still has the old DTO", async (locale) => {
    review.mockRejectedValueOnce(new ApiError(409, { status: 409, title: "Review conflict" }));
    await show(); await edit(); await act(async () => submit()); await flush();
    await show(original, "doc-a", locale);
    expect(input().value).toBe("9007199254740993.02");
    expect(button(dictionaries[locale].common.save).disabled).toBe(true);
    expect(document.body.textContent).toContain(dictionaries[locale].analyzer.reviewChanged);
    await act(async () => submit()); await flush(); expect(review).toHaveBeenCalledTimes(1);
  });
  it("keeps decisions locked until successful cache refresh completes", async () => {
    const refresh = deferred<void>(); vi.spyOn(client, "invalidateQueries").mockReturnValue(refresh.promise);
    await show(); await edit(); await act(async () => submit()); await flush();
    expect(button(dictionaries.ru.analyzer.edit).disabled).toBe(true);
    await act(async () => submit()); await flush(); expect(review).toHaveBeenCalledTimes(1);
    await act(async () => refresh.resolve()); await flush();
    expect(document.querySelector("form")).toBeNull();
    expect(button(dictionaries.ru.analyzer.edit).disabled).toBe(false);
  });
  it("preserves structured party edits across a competing field update", async () => {
    const party = { ...original, value_type: "party", current_value: '{"legal_form":"ТОО","name":"Synthetic original"}' };
    await show(party); await click(dictionaries.ru.analyzer.edit);
    const name = document.querySelector<HTMLInputElement>('input[name="party_name"]')!;
    name.value = "Synthetic draft";
    await show({ ...party, review_seq: 8, current_value: '{"legal_form":"ЖШС","name":"Synthetic competing"}' }, "doc-a", "kk");
    expect(document.querySelector<HTMLInputElement>('input[name="party_name"]')!.value).toBe("Synthetic draft");
    expect(document.querySelector<HTMLSelectElement>('select[name="legal_form"]')!.value).toBe("ТОО");
    expect(button(dictionaries.kk.common.save).disabled).toBe(true);
  });
  it("sends the initial sequence zero exactly", async () => {
    await show({ ...original, review_seq: 0 }); await edit(); await act(async () => submit()); await flush();
    expect(review).toHaveBeenCalledExactlyOnceWith("doc-a", "field-a", expect.objectContaining({ expected_seq: 0 }));
  });
  it("does not replay a failed decision when global mutation retries are enabled", async () => {
    client.setDefaultOptions({ mutations: { retry: 1, retryDelay: 0 } }); review.mockRejectedValue(new Error("Connection lost"));
    await show(); await edit(); await act(async () => submit()); await flush();
    expect(review).toHaveBeenCalledTimes(1);
    expect(input().value).toBe("9007199254740993.02");
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(apiErrorCopy(undefined, "ru"));
  });
});

it.each(["ru", "kk"] as const)("refreshes findings and explains a saved correction with failed revalidation in %s", async (locale) => {
  review.mockResolvedValueOnce({ ...receipt, action: "correct", revalidation: { status: "failed", run_id: "failed-run" } });
  const invalidations = vi.spyOn(client, "invalidateQueries");
  await show(original, "doc-a", locale);
  await click(dictionaries[locale].analyzer.edit);
  input().value = "101";
  await act(async () => submit()); await flush();
  expect(review).toHaveBeenCalledTimes(1);
  expect(invalidations).toHaveBeenCalledWith({ queryKey: ["fields", "doc-a"] });
  expect(invalidations).toHaveBeenCalledWith({ queryKey: ["findings"] });
  expect(invalidations).toHaveBeenCalledWith({ queryKey: ["finding"] });
  expect(document.querySelector("form")).toBeNull();
  expect(container.textContent).toContain(locale === "ru" ? "Исправление сохранено" : "Түзету сақталды");
  expect(container.textContent).toContain(locale === "ru" ? "отправлять исправление повторно не нужно" : "түзетуді қайта жіберудің қажеті жоқ");
  expect(container.querySelector('[role="alert"]')).toBeNull();
});

it("keeps a successful correction successful when cache refresh fails", async () => {
  review.mockResolvedValueOnce({ ...receipt, action: "correct", revalidation: { status: "completed", run_id: "fresh-run" } });
  vi.spyOn(client, "invalidateQueries").mockRejectedValue(new Error("synthetic readback unavailable"));
  await show(); await edit(); await act(async () => submit()); await flush();
  expect(review).toHaveBeenCalledTimes(1);
  expect(document.querySelector("form")).toBeNull();
  expect(container.textContent).toContain("Исправление сохранено. Детерминированная проверка обновлена.");
  expect(container.querySelector('[role="alert"]')).toBeNull();
});

it("does not claim complete checking for incomplete source inputs", async () => {
  review.mockResolvedValueOnce({ ...receipt, action: "correct", revalidation: { status: "incomplete", run_id: "partial-run" } });
  await show(); await edit(); await act(async () => submit()); await flush();
  expect(container.textContent).toContain("часть исходных данных неполная");
  expect(container.textContent).not.toContain("Детерминированная проверка обновлена");
});


describe.each(["ru", "kk"] as const)("%s optional document subtype", (locale) => {
  it("labels a supplementary agreement from the current reviewed value without changing source values", async () => {
    const t = dictionaries[locale];
    await show({ ...original, field_name: "doc_subtype", value_type: "string", current_value: "supplementary_agreement", normalized_value: "contract" }, "doc-a", locale);
    expect(container.querySelector("h3")?.textContent).toBe(t.fields.doc_subtype);
    expect(container.querySelector(".field-value")?.textContent).toBe(t.analyzer.docSubtypes.supplementary_agreement);
    expect(container.textContent).not.toContain("supplementary_agreement");
    await show({ ...original, field_name: "doc_subtype", value_type: "string", current_value: null }, "doc-a", locale);
    expect(container.querySelector(".field-value")?.textContent).toBe(t.ui.notFound);
    await show({ ...original, field_name: "doc_subtype", value_type: "string", current_value: "future_private_type" }, "doc-a", locale);
    expect(container.querySelector(".field-value")?.textContent).toBe(t.ui.unknownType);
    expect(container.textContent).not.toContain("future_private_type");
  });
});


describe.each(["ru", "kk"] as const)("%s uncertain field decision", (locale) => {
  it.each(["network", "server"] as const)("refreshes authoritative fields and correction findings after a %s failure without replay", async (kind) => {
    review.mockRejectedValueOnce(kind === "network" ? new Error("Synthetic lost response") : new ApiError(503, { status: 503, title: "Unavailable" }));
    const invalidations = vi.spyOn(client, "invalidateQueries");
    await show(original, "doc-a", locale);
    await click(dictionaries[locale].analyzer.edit); input().value = "101";
    await act(async () => submit()); await flush();
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["fields", "doc-a"] });
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["findings"] });
    expect(invalidations).toHaveBeenCalledWith({ queryKey: ["finding"] });
    expect(document.body.textContent).toContain(locale === "ru" ? "Ответ на решение не получен" : "Шешімге жауап алынбады");
    expect(input().value).toBe("101");
    await show({ ...original, review_seq: 8, current_value: "101" }, "doc-a", locale);
    expect(button(dictionaries[locale].common.save).disabled).toBe(true);
    await act(async () => submit()); await flush();
    expect(review).toHaveBeenCalledTimes(1);
  });
  it("keeps conflict rejection visible when its readback fails", async () => {
    review.mockRejectedValueOnce(new ApiError(409, { status: 409, title: "Synthetic conflict" }));
    vi.spyOn(client, "invalidateQueries").mockRejectedValue(new Error("Synthetic readback failure"));
    await show(original, "doc-a", locale); await click(dictionaries[locale].analyzer.edit);
    await act(async () => submit()); await flush();
    expect(document.body.textContent).toContain(dictionaries[locale].analyzer.reviewChanged);
    expect(button(dictionaries[locale].common.save).disabled).toBe(true);
    expect(review).toHaveBeenCalledTimes(1);
  });
});


it.each(["approve", "reject"] as const)("reconciles an uncertain %s without inventing a validation run", async (action) => {
  review.mockRejectedValueOnce(new Error("Synthetic lost response"));
  const invalidations = vi.spyOn(client, "invalidateQueries");
  await show(); await click(action === "approve" ? dictionaries.ru.analyzer.approve : dictionaries.ru.ui.reject); await flush();
  expect(invalidations).toHaveBeenCalledExactlyOnceWith({ queryKey: ["fields", "doc-a"] });
  expect(review).toHaveBeenCalledTimes(1);
});
it("does not refresh for a definitive rejected request", async () => {
  review.mockRejectedValueOnce(new ApiError(422, { status: 422, title: "Invalid correction" }));
  const invalidations = vi.spyOn(client, "invalidateQueries");
  await show(); await edit(); await act(async () => submit()); await flush();
  expect(invalidations).not.toHaveBeenCalled();
  expect(document.body.textContent).not.toContain("Ответ на решение не получен");
});
it("reconciles an uncertain correction against its original document after navigation", async () => {
  const response = deferred<Review>(); review.mockReturnValueOnce(response.promise);
  const invalidations = vi.spyOn(client, "invalidateQueries");
  await show(); await edit(); await act(async () => submit()); await flush();
  await show({ ...original, id: "field-b" }, "doc-b"); await click(dictionaries.ru.analyzer.edit);
  input().value = "555";
  await act(async () => response.reject(new Error("Synthetic lost response"))); await flush();
  expect(input().value).toBe("555");
  expect(invalidations).toHaveBeenCalledWith({ queryKey: ["fields", "doc-a"] });
  expect(invalidations).not.toHaveBeenCalledWith({ queryKey: ["fields", "doc-b"] });
  expect(document.body.textContent).not.toContain("Ответ на решение не получен");
});

describe.each(["ru", "kk"] as const)("%s correction dialog keyboard return", (locale) => {
  it.each(["cancel", "saved", "pending"] as const)("returns focus to its field after %s", async (outcome) => {
    const response = deferred<Review>();
    if (outcome === "pending") review.mockReturnValueOnce(response.promise);
    await show(original, "doc-a", locale);
    const editButton = button(dictionaries[locale].analyzer.edit);
    editButton.focus();
    await click(dictionaries[locale].analyzer.edit);
    if (outcome !== "cancel") { await act(async () => submit()); await flush(); }
    if (outcome !== "saved") await click(dictionaries[locale].common.cancel);
    await flush();
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(outcome === "pending" ? container.querySelector("article") : editButton);
    if (outcome === "pending") {
      await act(async () => response.resolve(receipt)); await flush();
      expect(document.activeElement).toBe(container.querySelector("article"));
    }
  });
});

it.each(["ru", "kk"] as const)("retains a draft but fences all decisions while field readback is unavailable in %s", async (locale) => {
  const t = dictionaries[locale];
  await show(original, "doc-a", locale); await click(t.analyzer.edit);
  input().value = "101";
  const draft = input(); draft.focus();
  await show(original, "doc-a", locale, undefined, true);
  expect(input()).toBe(draft);
  expect(input().value).toBe("101");
  expect(document.activeElement).toBe(draft);
  expect(button(t.common.save).disabled).toBe(true);
  await act(async () => submit()); await flush();
  expect(review).not.toHaveBeenCalled();
  await click(t.common.cancel);
  expect(button(t.analyzer.approve).disabled).toBe(true);
  expect(button(t.ui.reject).disabled).toBe(true);
  expect(button(t.analyzer.edit).disabled).toBe(true);
  await show(original, "doc-a", locale);
  expect(button(t.analyzer.edit).disabled).toBe(false);
});
