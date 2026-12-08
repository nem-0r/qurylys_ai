// @vitest-environment jsdom
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { annotationApi } from "@/lib/api/annotation";
import { ApiError } from "@/lib/api/client";
import type { AnnotationForm, Dispute, ScoreRun, TaskDetail } from "@/lib/api/annotation-types";
import type { Locale } from "@/lib/locale-store";
import { annotationCopy, fieldLabel } from "@/lib/annotation-copy";
import { dictionaries } from "@/lib/locale-store";
import { LocalePreview } from "./i18n-provider";

const workspace = vi.hoisted(() => ({
  projectId: "p1", setProjectId: vi.fn(), isPending: false, isError: false, refetch: vi.fn(),
  projects: [{ id: "p1", name: "Синтетический проект" }, { id: "p2", name: "Второй" }] as { id: string; name: string }[],
}));
vi.mock("./providers", () => ({ useWorkspace: () => workspace }));
vi.mock("next/navigation", () => ({ usePathname: () => "/research/annotation", useSearchParams: () => new URLSearchParams() }));
vi.mock("./use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic" }, retry: vi.fn() }) }));
vi.mock("./pdf-viewer", async () => {
  const React = await import("react");
  return {
    PdfViewer: ({ onPick, onPageChange, sourcePage, sourceBbox }: { sourceBbox?: readonly number[]; onPick?: (p: unknown) => void; onPageChange?: (n: number | null) => void; sourcePage?: number }) => {
      React.useEffect(() => { onPageChange?.(3); }, [onPageChange]);
      return React.createElement("div", { "data-pdf-page": sourcePage, "data-pdf-bbox": JSON.stringify(sourceBbox), "data-pdf-picking": String(!!onPick) },
        React.createElement("form", { "data-pdf-navigation": true, onSubmit: (event: { preventDefault: () => void }) => event.preventDefault() }, React.createElement("button", { type: "submit" }, "mock-pdf-go")),
        React.createElement("button", { type: "button", id: "mock-pick", onClick: () => onPick?.({ page: 3, bbox: [10, 20, 110, 60], pageWidth: 600, pageHeight: 800 }) }, "mock-pdf"),
        React.createElement("button", { type: "button", id: "mock-page-pending", onClick: () => onPageChange?.(null) }, "page-pending"),
        React.createElement("button", { type: "button", id: "mock-page-two", onClick: () => onPageChange?.(2) }, "page-two"),
        React.createElement("button", { type: "button", id: "mock-pick-two", onClick: () => onPick?.({ page: 2, bbox: [5, 6, 50, 60], pageWidth: 600, pageHeight: 800 }) }, "pick-two"));
    },
  };
});
import { AnnotationPage, CreateTask } from "./annotation-page";
import { AnnotationTaskPage } from "./annotation-task";
import { AnnotationWorkspace } from "./annotation-workspace";
import { AnnotationDisputes, DisputeCard } from "./annotation-disputes";
import { AnnotationProblem } from "./annotation-problem";
import { AnnotationMetrics, ScoreView } from "./annotation-metrics";
import { AnnotationGuidelines } from "./annotation-guidelines";
import { ResearchTabs } from "./research-tabs";

interface Call { url: string; method: string; body?: any } // eslint-disable-line @typescript-eslint/no-explicit-any
let calls: Call[] = [];
let router: (call: Call) => { status?: number; body: unknown } | undefined = () => undefined;
let root: Root, host: HTMLDivElement, client: QueryClient;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  calls = [];
  router = () => undefined;
  localStorage.clear();
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const call: Call = { url: String(input), method: init?.method ?? "GET", body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined };
    calls.push(call);
    const hit = router(call);
    if (!hit) return Response.json({ status: 404, title: "Unrouted" }, { status: 404 });
    return Response.json(hit.body, { status: hit.status ?? 200 });
  });
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } } });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); host.remove();
  vi.restoreAllMocks(); vi.unstubAllGlobals();
});

async function show(child: ReactNode, locale: Locale = "ru") {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, child))));
  await flush();
}
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); }
function setValue(el: Element, value: string) {
  const input = el as HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value")!.set!.call(input, value);
  input.dispatchEvent(new Event(input instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
}
async function fill(el: Element, value: string) { await act(async () => setValue(el, value)); }
async function click(el: Element | null | undefined) { if (!el) throw new Error("Missing element"); await act(async () => (el as HTMLElement).click()); await flush(); }
function byText(selector: string, text: string): HTMLElement {
  const found = [...document.querySelectorAll<HTMLElement>(selector)].find((e) => e.textContent?.trim() === text);
  if (!found) throw new Error(`Missing ${selector}: ${text}`);
  return found;
}
const unit = (key: string) => document.querySelector<HTMLInputElement>(`[data-unit="${key}"]`)!;
const labelPosts = () => calls.filter((c) => c.method === "POST" && c.url.includes("/labels"));

const CONTRACT = ["contract_number", "contract_date", "customer", "contractor", "total_amount", "currency", "completion_deadline"];
const TYPES: Record<string, string> = { contract_date: "date", customer: "party", contractor: "party", total_amount: "decimal", currency: "currency", completion_deadline: "deadline" };
const contractForm = (over: Partial<AnnotationForm> = {}): AnnotationForm => ({
  task_id: "t1", document_id: "d1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", pages: 3, sampled_pages: null,
  fields: CONTRACT.map((name) => ({ name, value_type: TYPES[name] ?? "string", scored: true })), row_kinds: null, labels: [], submitted: false, system: null, ...over,
});
const boqForm = (over: Partial<AnnotationForm> = {}): AnnotationForm => ({
  ...contractForm(), schema: "boq_v1", sampled_pages: [2, 4], row_kinds: ["item", "section", "subtotal", "total"],
  fields: ["row_kind", "item_code", "description", "unit", "quantity", "unit_price", "line_total"].map((name) => ({ name, value_type: "string", scored: name !== "row_kind" })), ...over,
});
const FORM_URL = /\/eval\/tasks\/t1\/documents\/d1\/form/;
function formRoute(form: AnnotationForm) {
  router = (c) => {
    if (FORM_URL.test(c.url)) return { body: form };
    if (c.url.endsWith("/documents/d1")) return { body: { id: "d1", project_id: "p1", filename_original: "contract_ru.pdf", doc_type: "contract", page_count: 3, status: "COMPLETED" } };
    if (c.method === "POST" && c.url.includes("/labels")) return { status: 201, body: { saved: [], submitted: c.body.submit } };
    return undefined;
  };
}
const workspaceEl = (role: "A" | "B" = "A") => createElement(AnnotationWorkspace, { taskId: "t1", documentId: "d1", annotator: "Aida", role });

describe("large BoQ annotation saves", () => {
  it.each((["ru", "kk"] as const).flatMap((locale) => [false, true].map((unchangedFirst) => ({ locale, unchangedFirst }))))("retains earlier possible heads across repeated response loss ($locale, unchangedFirst=$unchangedFirst)", async ({ locale, unchangedFirst }) => {
    const copy = annotationCopy(locale);
    formRoute(contractForm({ labels: [{
      id: "baseline-number", document_id: "d1", annotator: "Aida", role: "A",
      field_name: "contract_number", line_key: "", flag: "value",
      raw_value: "BASELINE", canonical_value: "BASELINE", evidence: null,
      mode: "blind", guideline_version: "ag-1", rationale: null, comment: null,
      supersedes_id: null, submitted: false, created_at: "2026-11-13T05:00:00Z",
    }] }));
    const save = vi.spyOn(annotationApi, "saveLabels")
      .mockRejectedValueOnce(new TypeError("First response lost"))
      .mockRejectedValueOnce(new TypeError("Second response lost"))
      .mockResolvedValue({ saved: [], submitted: false });
    await show(workspaceEl(), locale);
    for (const value of unchangedFirst ? ["BASELINE", "POSSIBLE-HEAD"] : ["POSSIBLE-HEAD", "BASELINE"]) {
      await fill(unit("contract_number|"), value);
      await click(byText("button", copy.saveDraft));
    }
    // The first request could have committed and the second rolled back (or
    // vice versa). Returning to the original value cannot prove a clean form.
    await fill(unit("contract_number|"), "BASELINE");
    const uncertain = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(uncertain);
    expect(uncertain.defaultPrevented).toBe(true);
    expect(save).toHaveBeenCalledTimes(2);
    // Acknowledged replacement resolves all earlier alternatives for this unit.
    await click(byText("button", copy.saveDraft));
    const clean = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);
    expect(save).toHaveBeenCalledTimes(3);
    expect(host.textContent).toContain(copy.draftSaved);
  });

  it.each((["ru", "kk"] as const).flatMap((locale) => [false, true].flatMap((final) => ["transport", "decode", "server", "timeout"].map((failure) => ({ locale, final, failure })))))("reloads committed heads after an unacknowledged first write ($locale, final=$final, $failure)", async ({ locale, final, failure }) => {
    const copy = annotationCopy(locale);
    const initial = contractForm();
    let persisted = initial;
    formRoute(initial);
    const base = router;
    router = (call) => FORM_URL.test(call.url) ? { body: persisted } : base(call);
    const save = vi.spyOn(annotationApi, "saveLabels").mockImplementationOnce(async (_task, _document, input) => {
      // The DB committed, but the transport lost the very first response.
      // No portion was acknowledged by the client. This is an uncertain write,
      // not a confirmed rollback and not a confirmed successful save.
      persisted = { ...initial, submitted: input.submit, labels: input.labels.map((label, index) => ({
        ...label, id: `uncertain-${index}`, document_id: "d1", annotator: input.annotator, role: input.role,
        canonical_value: label.raw_value ?? null, raw_value: label.raw_value ?? null,
        line_key: label.line_key ?? "", evidence: label.evidence ?? null, comment: label.comment ?? null,
        mode: "blind", guideline_version: "ag-1", rationale: null, supersedes_id: null,
        submitted: input.submit, created_at: "2026-11-13T06:00:00Z",
      })) };
      if (failure === "server" || failure === "timeout") {
        const status = failure === "server" ? 503 : 408;
        throw new ApiError(status, { status, title: "Synthetic uncertain response" });
      }
      if (failure === "decode") throw new SyntaxError("Synthetic truncated JSON after commit");
      throw new TypeError("Synthetic response lost after commit");
    });
    await show(workspaceEl(), locale);
    await fill(unit("contract_number|"), "SYNTHETIC-UNCERTAIN-42");
    if (final) for (const field of CONTRACT.filter((field) => field !== "contract_number")) {
      await click(unit(`${field}|`).parentElement!.querySelector("button[aria-pressed]"));
    }
    await click(byText("button", final ? copy.submit : copy.saveDraft));
    expect(save).toHaveBeenCalledOnce();
    expect(unit("contract_number|").value).toBe("SYNTHETIC-UNCERTAIN-42");
    expect(host.textContent).not.toContain(copy.draftSaved);
    expect(host.textContent).not.toContain(copy.submittedOk);
    expect(host.textContent).toContain(copy.saveOutcomeUnknown);
    if (!final) {
      // Reverting to the old initial value is still unsafe: the server may
      // now hold the sent value, so the pre-write baseline is uncertain.
      await fill(unit("contract_number|"), "");
    }
    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);
    const formKey = ["annotation-form", "t1", "d1", "Aida", "A"];
    expect(client.getQueryState(formKey)?.isInvalidated).toBe(true);
    expect(calls.filter((call) => FORM_URL.test(call.url))).toHaveLength(1);
    // The current rejected draft stays intact; a later mount must GET actual
    // heads (and lock if finalization committed), without retrying the POST.
    await show(null, locale);
    await show(workspaceEl(), locale);
    expect(unit("contract_number|").value).toBe("SYNTHETIC-UNCERTAIN-42");
    expect(unit("contract_number|").matches(":disabled")).toBe(final);
    expect(calls.filter((call) => FORM_URL.test(call.url))).toHaveLength(2);
    expect(save).toHaveBeenCalledOnce();
  });

  it.each(["ru", "kk"] as const)("does not silently omit a possibly committed new cell on retry (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    formRoute(boqForm());
    const save = vi.spyOn(annotationApi, "saveLabels").mockRejectedValueOnce(new TypeError("Synthetic uncertain commit"))
      .mockResolvedValue({ saved: [], submitted: false });
    await show(workspaceEl(), locale);
    await click(byText("button", copy.addLine));
    await fill(unit("quantity|p2:r1"), "42");
    await click(byText("button", copy.saveDraft));
    expect(save).toHaveBeenCalledOnce();
    const remove = host.querySelector<HTMLButtonElement>(`button[aria-label="${copy.removeLine} p2:r1"]`)!;
    expect(remove.disabled).toBe(true);
    expect(remove.title).toBe(copy.removeUncertainLocked);
    await fill(unit("quantity|p2:r1"), "");
    await click(byText("button", copy.saveDraft));
    expect(save).toHaveBeenCalledOnce();
    expect(unit("quantity|p2:r1").getAttribute("aria-invalid")).toBe("true");
    expect(host.textContent).toContain(copy.uncertainValueCleared);
    expect(host.textContent).not.toContain("Ничего не сохранено");
    await click(unit("quantity|p2:r1").parentElement!.querySelector("button[aria-pressed]"));
    await click(byText("button", copy.saveDraft));
    expect(save).toHaveBeenCalledTimes(2);
    expect(save.mock.calls[1][2].labels.find((label) => label.field_name === "quantity")?.flag).toBe("not_present");
    expect(host.textContent).toContain(copy.draftSaved);
    const clean = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);
  });

  it.each(["ru", "kk"] as const)("requires a fresh form after invalidation, retaining GET retry after failure (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    const formKey = ["annotation-form", "t1", "d1", "Aida", "A"];
    client.setQueryData(formKey, contractForm());
    await client.invalidateQueries({ queryKey: formKey, refetchType: "none" });
    formRoute(contractForm());
    vi.spyOn(annotationApi, "form").mockRejectedValueOnce(new ApiError(503, { status: 503, title: "Unavailable" }));
    await show(workspaceEl(), locale);
    expect(host.querySelector('[data-unit="contract_number|"]')).toBeNull();
    expect(host.querySelector('[role="alert"]')).not.toBeNull();
    expect(labelPosts()).toHaveLength(0);
    await click(byText("button", copy.refresh));
    expect(unit("contract_number|")).not.toBeNull();
    expect(client.getQueryState(formKey)?.isInvalidated).toBe(false);
    expect(labelPosts()).toHaveLength(0);
  });
  it.each(["ru", "kk"] as const)("tracks the acknowledged baseline after a later portion fails (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    const labels = Array.from({ length: 286 }, (_, row) => boqForm().fields.map(({ name }) => ({
      id: `baseline-${row}-${name}`, document_id: "d1", annotator: "Aida", role: "A" as const,
      field_name: name, line_key: `p2:r${row + 1}`, flag: "value" as const,
      raw_value: name === "row_kind" ? "item" : "1", canonical_value: "1", evidence: null,
      mode: "blind" as const, guideline_version: "ag-1", rationale: null, comment: null,
      supersedes_id: null, submitted: false, created_at: "2026-11-11T10:00:00Z",
    }))).flat();
    formRoute(boqForm({ labels }));
    const base = router;
    router = (call) => call.method === "POST" && call.url.endsWith("/labels") && labelPosts().length === 2
      ? { status: 503, body: { status: 503, title: "Unavailable" } } : base(call);
    await show(workspaceEl(), locale);
    let quantity = unit("quantity|p2:r1");
    await fill(quantity, "2");
    await click(byText("button", copy.saveDraft));
    expect(labelPosts().map((call) => call.body.labels.length)).toEqual([2000, 2]);
    expect(host.textContent).toContain(copy.partialDraftSaved);
    const formKey = ["annotation-form", "t1", "d1", "Aida", "A"];
    expect(client.getQueryState(formKey)?.isInvalidated).toBe(true);
    // Do not replace the current editor or trigger a failed background read
    // while the annotator still has the rejected portion to repair.
    expect(calls.filter((call) => FORM_URL.test(call.url))).toHaveLength(1);
    // The server now holds 2, even though the overall operation failed.
    // Returning to the value loaded on entry must still protect this new edit.
    await fill(quantity, "1");
    const reverted = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(reverted);
    expect(reverted.defaultPrevented).toBe(true);
    // All unsent values match their prior heads; the acknowledged value is clean.
    await fill(quantity, "2");
    const acknowledged = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(acknowledged);
    expect(acknowledged.defaultPrevented).toBe(false);
    expect(labelPosts()).toHaveLength(2);
    // Returning to the workspace must read the actual saved heads rather than
    // reuse the pre-save form forever (the form normally has infinite freshness).
    const afterPartial = router;
    router = (call) => FORM_URL.test(call.url) ? { body: boqForm({ labels: labels.map((label) =>
      label.field_name === "quantity" && label.line_key === "p2:r1" ? { ...label, raw_value: "2" } : label) }) } : afterPartial(call);
    await show(null, locale);
    await show(workspaceEl(), locale);
    quantity = unit("quantity|p2:r1");
    expect(quantity.value).toBe("2");
    expect(calls.filter((call) => FORM_URL.test(call.url))).toHaveLength(2);
    await fill(quantity, "3");
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()).toHaveLength(4);
    expect(host.textContent).toContain(copy.draftSaved);
    const retried = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(retried);
    expect(retried.defaultPrevented).toBe(false);
  }, 30000);
  it.each(["ru", "kk"] as const)("retains acknowledged rows and dirty edits when the second portion fails (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    const fields = boqForm().fields.map((field) => field.name);
    const labels = Array.from({ length: 285 }, (_, row) => fields.map((field) => ({
      id: `saved-${row}-${field}`, document_id: "d1", annotator: "Aida", role: "A" as const,
      field_name: field, line_key: `p2:r${row + 1}`, flag: "value" as const,
      raw_value: field === "row_kind" ? "item" : "1", canonical_value: "1", evidence: null,
      mode: "blind" as const, guideline_version: "ag-1", rationale: null, comment: null,
      supersedes_id: null, submitted: false, created_at: "2026-11-11T10:00:00Z",
    }))).flat();
    formRoute(boqForm({ labels }));
    const base = router;
    let failed = false;
    router = (call) => {
      if (call.method === "POST" && call.url.endsWith("/labels")) {
        expect(call.body.labels.length).toBeLessThanOrEqual(2000);
        if (labelPosts().length === 2) {
          failed = true;
          return { status: 422, body: { status: 422, title: "Invalid", type: "urn:qurylys:invalid-label", errors: [{ field_name: "line_total", line_key: "p2:r286", code: "invalid-amount" }] } };
        }
        return { status: 201, body: { saved: [], submitted: call.body.submit } };
      }
      if (failed && FORM_URL.test(call.url)) return { status: 503, body: { status: 503, title: "Unavailable" } };
      return base(call);
    };
    await show(workspaceEl(), locale);
    await click(byText("button", copy.addLine));
    for (const field of fields.filter((field) => field !== "row_kind")) await fill(unit(`${field}|p2:r286`), field === "line_total" ? "bad" : "1");
    await click(byText("button", locale === "kk" ? copy.submit : copy.saveDraft));
    expect(labelPosts().map((call) => [call.body.labels.length, call.body.submit])).toEqual([[2000, false], [2, locale === "kk"]]);
    expect(host.textContent).toContain(copy.partialDraftSaved);
    expect(host.textContent).not.toContain(copy.draftSaved);
    expect(unit("line_total|p2:r286").value).toBe("bad");
    expect(unit("line_total|p2:r286").getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(unit("line_total|p2:r286"));
    const remove = host.querySelector<HTMLButtonElement>(`button[aria-label="${copy.removeLine} p2:r286"]`)!;
    expect(remove.disabled).toBe(true);
    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);
    // The first portion really saved quantity. Omitting it cannot clear that
    // server head, even though the entire operation did not succeed.
    await fill(unit("quantity|p2:r286"), "");
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()).toHaveLength(2);
    expect(unit("quantity|p2:r286").getAttribute("aria-invalid")).toBe("true");
    await fill(unit("quantity|p2:r286"), "1");
    await fill(unit("line_total|p2:r286"), "1");
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()).toHaveLength(4);
    expect(host.textContent).toContain(copy.draftSaved);
    expect(host.textContent).not.toContain(copy.partialDraftSaved);
    const cleanUnload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(cleanUnload);
    expect(cleanUnload.defaultPrevented).toBe(false);
  }, 30000);
});

describe("annotation publication cache coherence", () => {
  it.each((["ru", "kk"] as const).flatMap((locale) => [false, true].map((conflict) => ({ locale, conflict }))))("refreshes cached progress, agreement and disputes after publication ($locale, conflict=$conflict)", async ({ locale, conflict }) => {
    const task: TaskDetail = { id: "t1", name: "Synthetic cache task", project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open", boq_sample_pages: 2, created_at: "2026-11-11T10:00:00Z", documents: [], progress: { docs: 1, labelled_by_A: 0, labelled_by_B: 0, disputed: 0, resolved: 0 } };
    const published = { ...task, progress: { ...task.progress, labelled_by_A: 1, labelled_by_B: 1, resolved: 1 } };
    client.setQueryData(["annotation-tasks"], [task]);
    client.setQueryData(["annotation-agreement", "t1"], { docs_with_both: 0, fields: [] });
    client.setQueryData(["annotation-disputes", "t1"], []);
    client.setQueryData(["annotation-scores", "t1"], []);
    client.setQueryData(["annotation-agreement", "other"], { fields: [] });
    formRoute(contractForm());
    const base = router;
    router = (call) => {
      if (conflict && call.method === "POST" && call.url.endsWith("/labels")) return { status: 409, body: { status: 409, title: "Conflict", type: "urn:qurylys:assignment-already-submitted" } };
      if (call.url.endsWith("/eval/tasks") && call.method === "GET") return { body: [published] };
      if (call.url.endsWith("/eval/tasks/t1")) return { body: published };
      if (call.url.endsWith("/agreement")) return { body: { docs_with_both: 1, fields: [{ field_name: "not_present_decision", n: 7, agreed: 7, percent: 1, kappa: null }] } };
      if (call.url.endsWith("/disputes")) return { body: [] };
      // The write succeeded but its follow-up form read failed.
      if (FORM_URL.test(call.url) && labelPosts().length) return { status: 503, body: { status: 503, title: "Unavailable" } };
      return base(call);
    };
    await show(workspaceEl(), locale);
    for (const field of CONTRACT) await click(unit(`${field}|`).parentElement!.querySelector("button[aria-pressed]"));
    await click(byText("button", conflict ? annotationCopy(locale).saveDraft : annotationCopy(locale).submit));
    expect(labelPosts()).toHaveLength(1);
    await show(createElement(AnnotationPage), locale);
    expect(host.querySelector("tbody tr")!.textContent).toContain(`${annotationCopy(locale).resolved} 1`);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await click(byText("button", annotationCopy(locale).sectionMetrics));
    expect(host.querySelector("#ann-agreement-title")!.closest("section")!.textContent).toContain("100");
    expect(host.textContent).toContain(locale === "ru" ? "Решение о наличии значения" : "Мәннің бар-жоғы туралы шешім");
    expect(host.textContent).not.toContain("not_present_decision");
    await click(byText("button", annotationCopy(locale).sectionDisputes));
    expect(calls.some((call) => call.url.endsWith("/disputes"))).toBe(true);
    expect(client.getQueryState(["annotation-agreement", "other"])?.isInvalidated).toBe(false);
    expect(client.getQueryState(["annotation-scores", "t1"])?.isInvalidated).toBe(false);
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(1);
  });
});

describe("task list and creation", () => {
  const docs = [
    { id: "c1", project_id: "p1", filename_original: "contract_ru.pdf", doc_type: "contract", page_count: 3 },
    { id: "b1", project_id: "p1", filename_original: "estimate.pdf", doc_type: "boq", page_count: 8 },
  ];
  function taskRoutes() {
    router = (c) => {
      if (c.url.endsWith("/eval/tasks") && c.method === "GET") return { body: [{ id: "t1", name: "Pilot 1", project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open", boq_sample_pages: 2, created_at: "2026-11-11T10:00:00Z", progress: { docs: 12, labelled_by_A: 1200, labelled_by_B: 3, disputed: 0, resolved: 0 } }] };
      if (c.url.includes("/projects/p1/documents")) return { body: { items: docs, next_cursor: null } };
      if (c.url.endsWith("/eval/tasks") && c.method === "POST") return { status: 201, body: { id: "t2" } };
      return undefined;
    };
  }
  it.each(["ru", "kk"] as const)("retains a link to the acknowledged task after list refresh failure (%s)", async (locale) => {
    taskRoutes();
    const base = router;
    let created = false, failRead = true;
    router = (call) => {
      if (call.method === "POST" && call.url.endsWith("/eval/tasks")) created = true;
      if (created && failRead && call.method === "GET" && call.url.endsWith("/eval/tasks")) {
        return { status: 503, body: { status: 503, title: "Unavailable" } };
      }
      return base(call);
    };
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationPage), locale);
    expect(host.querySelector("[data-task-created]")).toBeNull();
    await fill(host.querySelector('input[name="task-name"]')!, "Synthetic confirmed task");
    await click(host.querySelector('input[name="document"]'));
    await click(byText("button", copy.createTask));
    const receipt = host.querySelector('[data-task-created][role="status"]');
    expect(receipt).not.toBeNull();
    expect(receipt?.textContent).toContain(copy.taskCreated);
    expect(receipt?.querySelector("a")?.getAttribute("href")).toBe("/research/annotation/t2");
    expect(receipt?.querySelector("a")?.textContent).toBe(copy.open);
    expect(host.querySelector("[data-create-uncertain]")).toBeNull();
    expect(host.querySelector<HTMLInputElement>('input[name="task-name"]')?.value).toBe("");
    const departure = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(departure);
    expect(departure.defaultPrevented).toBe(false);
    expect(client.getQueryState(["annotation-tasks"])?.status).toBe("error");
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(1);
    failRead = false;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-tasks"] }); });
    await flush();
    expect(client.getQueryState(["annotation-tasks"])?.status).toBe("success");
    expect(host.querySelector('[data-task-created] a')?.getAttribute("href")).toBe("/research/annotation/t2");
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(1);
  });
  it.each(["ru", "kk"] as const)("shows creation acknowledgement while the list read is still pending (%s)", async (locale) => {
    taskRoutes();
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    vi.spyOn(annotationApi, "tasks").mockResolvedValueOnce([]).mockImplementationOnce(async () => { await gate; return []; });
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationPage), locale);
    await fill(host.querySelector('input[name="task-name"]')!, "Synthetic confirmed task");
    await click(host.querySelector('input[name="document"]'));
    try {
      await click(byText("button", copy.createTask));
      expect(client.isFetching({ queryKey: ["annotation-tasks"] })).toBe(1);
      expect(host.querySelector('[data-task-created] a')?.getAttribute("href")).toBe("/research/annotation/t2");
      expect(host.querySelector('[data-task-created]')?.textContent).toContain(copy.taskCreated);
      expect(calls.filter((call) => call.method === "POST")).toHaveLength(1);
    } finally {
      await act(async () => { release(); });
      await flush();
    }
  });
  it.each((["ru", "kk"] as const).flatMap((locale) =>
    ["committed", "absent", "read-failed", "503", "408", "decode"].map((outcome) => ({ locale, outcome })),
  ))("refreshes possibly created tasks without replay or draft loss ($locale, $outcome)", async ({ locale, outcome }) => {
    taskRoutes();
    const base = router;
    let attempted = false, readFailed = outcome === "read-failed";
    const copy = annotationCopy(locale);
    router = (call) => {
      if (attempted && call.method === "GET" && call.url.endsWith("/eval/tasks")) {
        if (readFailed) return { status: 503, body: { status: 503, title: "Unavailable" } };
        const response = base(call)!;
        return outcome === "absent" ? response : { body: [...response.body as object[], {
          id: "maybe-created", name: "Synthetic uncertain task", schema: "contract_v1", mode: "blind",
          created_at: "2026-11-13T05:00:00Z", progress: { docs: 1, labelled_by_A: 0, labelled_by_B: 0, disputed: 0, resolved: 0 },
        }] };
      }
      return base(call);
    };
    const send = vi.spyOn(annotationApi, "createTask").mockImplementationOnce(async () => {
      attempted = true;
      if (outcome === "503" || outcome === "408") throw new ApiError(Number(outcome), { status: Number(outcome), title: "Unavailable" });
      if (outcome === "decode") throw new SyntaxError("Truncated JSON response");
      throw new TypeError("Response lost after possible commit");
    }).mockResolvedValue({ id: "confirmed" } as Awaited<ReturnType<typeof annotationApi.createTask>>);
    await show(createElement(AnnotationPage), locale);
    client.setQueryData(["annotation-task", "other-task"], { sentinel: true });
    const name = host.querySelector<HTMLInputElement>('input[name="task-name"]')!;
    await fill(name, "Synthetic uncertain task");
    await click(host.querySelector('input[name="document"]'));
    await click(byText("button", copy.createTask));
    expect(send).toHaveBeenCalledTimes(1);
    expect(calls.filter((c) => c.method === "GET" && c.url.endsWith("/eval/tasks"))).toHaveLength(2);
    expect(host.querySelector("[data-create-uncertain]")?.textContent).toContain(copy.createOutcomeUnknown);
    expect(host.querySelector("[data-task-created]")).toBeNull();
    expect(name.value).toBe("Synthetic uncertain task");
    expect(host.querySelector<HTMLInputElement>('input[name="document"]')!.checked).toBe(true);
    const departure = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(departure);
    expect(departure.defaultPrevented).toBe(true);
    expect(client.getQueryState(["annotation-task", "other-task"])?.isInvalidated).toBe(false);
    readFailed = false;
    await click(host.querySelector("[data-create-uncertain] button"));
    expect(send).toHaveBeenCalledTimes(1);
    expect(host.querySelector("[data-create-uncertain]")).not.toBeNull();
    expect(!!host.querySelector('a[href="/research/annotation/maybe-created"]')).toBe(outcome !== "absent");
    await click(byText("button", copy.createTask));
    expect(send).toHaveBeenCalledTimes(2);
    expect(host.querySelector("[data-create-uncertain]")).toBeNull();
    expect(name.value).toBe("");
  });
  it.each(["ru", "kk"] as const)("keeps definite creation refusals distinct from uncertain writes (%s)", async (locale) => {
    taskRoutes();
    vi.spyOn(annotationApi, "createTask").mockRejectedValue(new ApiError(422, { status: 422, title: "Invalid" }));
    await show(createElement(AnnotationPage), locale);
    await fill(host.querySelector('input[name="task-name"]')!, "Synthetic refused task");
    await click(host.querySelector('input[name="document"]'));
    await click(byText("button", annotationCopy(locale).createTask));
    expect(host.querySelector("[data-create-uncertain]")).toBeNull();
    expect(calls.filter((c) => c.method === "GET" && c.url.endsWith("/eval/tasks"))).toHaveLength(1);
  });
  it.each(["ru", "kk"] as const)("localizes schema names in the list and task heading (%s)", async (locale) => {
    const expected = locale === "ru"
      ? ["Договор · версия 1", "Смета · версия 1 (выборка страниц)", "Неизвестная схема"]
      : ["Шарт · 1-нұсқа", "Смета · 1-нұсқа (беттер іріктемесі)", "Белгісіз схема"];
    const schemas = ["contract_v1", "boq_v1", "future_schema"];
    const tasks = schemas.map((schema, i) => ({
      id: `schema-${i}`, name: `Pilot ${i}`, project_id: "p1", schema, mode: "blind", guideline_version: "ag-1",
      status: "open", created_at: "2026-11-11T10:00:00Z",
      progress: { docs: 0, labelled_by_A: 0, labelled_by_B: 0, disputed: 0, resolved: 0 },
    }));
    client.setQueryData(["annotation-tasks"], tasks);
    client.setQueryData(["documents", "p1"], []);
    await show(createElement(AnnotationPage), locale);
    expect([...host.querySelectorAll("tbody tr td:nth-child(2)")].map((node) => node.textContent)).toEqual(expected);
    expect([...host.querySelectorAll('select[name="schema"] option')].map((node) => node.textContent)).toEqual(expected.slice(0, 2));
    for (const [i, task] of tasks.entries()) {
      client.setQueryData(["annotation-task", task.id], { ...task, documents: [] });
      await show(createElement(AnnotationTaskPage, { taskId: task.id }), locale);
      expect(host.querySelector(".eyebrow")?.textContent).toBe(expected[i]);
      expect(host.textContent).not.toContain(task.schema);
    }
    expect(calls.some((call) => call.method === "POST")).toBe(false);
  });
  it("renders RU with blind default, guideline ag-1 and a guidelines link", async () => {
    taskRoutes();
    await show(createElement(AnnotationPage));
    expect(document.body.textContent).toContain("Разметка документов");
    expect(document.body.textContent).toContain("Pilot 1");
    expect(document.body.textContent).toContain("1 200");
    expect((document.querySelector('select[name="mode"]') as HTMLSelectElement).value).toBe("blind");
    expect((document.querySelector('input[name="guideline"]') as HTMLInputElement).value).toBe("ag-1");
    expect(document.querySelector('a[href="/research/annotation/guidelines"]')?.textContent).toBe("Инструкция для разметчика");
    expect(document.querySelector('a[href="/research/annotation/t1"]')?.textContent).toBe("Pilot 1");
  });
  it("renders KK", async () => {
    taskRoutes();
    await show(createElement(AnnotationPage), "kk");
    expect(document.body.textContent).toContain("Құжаттарды белгілеу");
    expect(document.body.textContent).toContain("Тапсырма құру");
    expect(document.body.textContent).toContain("Белгілеушіге арналған нұсқаулық");
    expect(document.body.textContent).not.toContain("Создать задачу");
  });
  it("filters documents by the schema type and posts a blind contract task", async () => {
    taskRoutes();
    await show(createElement(AnnotationPage));
    const names = () => [...document.querySelectorAll('input[name="document"]')].map((e) => e.nextElementSibling?.textContent);
    expect(names()).toEqual(["contract_ru.pdf"]);
    await fill(document.querySelector('input[name="task-name"]')!, "Pilot 2");
    await click(document.querySelector('input[name="document"]'));
    await click(byText("button", "Создать задачу"));
    const post = calls.find((c) => c.method === "POST" && c.url.endsWith("/eval/tasks"))!;
    expect(post.body).toEqual({ name: "Pilot 2", project_id: "p1", document_ids: ["c1"], schema: "contract_v1", mode: "blind", guideline_version: "ag-1", annotators_required: 2 });
    await fill(document.querySelector('select[name="schema"]')!, "boq_v1");
    expect(names()).toEqual(["estimate.pdf"]);
  });
  it.each(["ru", "kk"] as const)("focuses and describes task creation errors without losing the draft (%s)", async (locale) => {
    taskRoutes();
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationPage), locale);
    const name = host.querySelector<HTMLInputElement>('input[name="task-name"]')!;
    const doc = host.querySelector<HTMLInputElement>('input[name="document"]')!;
    await fill(name, "   ");
    await click(byText("button", copy.createTask));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    expect(document.activeElement).toBe(name);
    expect(name.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(name.getAttribute("aria-describedby")!)?.textContent).toBe(copy.nameRequired);
    await fill(name, "Synthetic keyboard task");
    expect(name.getAttribute("aria-invalid")).toBe("false");
    expect(host.textContent).not.toContain(copy.nameRequired);
    await click(byText("button", copy.createTask));
    expect(document.activeElement).toBe(doc);
    const group = host.querySelector<HTMLFieldSetElement>("fieldset.ann-docs")!;
    expect(group.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(group.getAttribute("aria-describedby")!)?.textContent).toBe(copy.pickDocuments);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    await click(doc);
    expect(group.getAttribute("aria-invalid")).toBe("false");
    expect(host.textContent).not.toContain(copy.pickDocuments);
    expect(name.value).toBe("Synthetic keyboard task");
    await click(byText("button", copy.createTask));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect(calls.find((c) => c.method === "POST")!.body.document_ids).toEqual(["c1"]);
  });
  it.each(["ru", "kk"] as const)("focuses the document group when there are no eligible task documents (%s)", async (locale) => {
    client.setQueryData(["documents", "p1"], []);
    await show(createElement(CreateTask, { projectId: "p1", projects: workspace.projects }), locale);
    await fill(host.querySelector('input[name="task-name"]')!, "Synthetic empty project");
    await click(byText("button", annotationCopy(locale).createTask));
    expect(document.activeElement).toBe(host.querySelector("fieldset.ann-docs"));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });
  it("creates a single-annotator task and explains the trade-off (RU/KK)", async () => {
    taskRoutes();
    await show(createElement(AnnotationPage));
    expect((document.querySelector('select[name="annotators-required"]') as HTMLSelectElement).value).toBe("2");
    expect(document.body.textContent).toContain("согласованность разметчиков не измеряется");
    await fill(document.querySelector('input[name="task-name"]')!, "Solo");
    await fill(document.querySelector('select[name="annotators-required"]')!, "1");
    await click(document.querySelector('input[name="document"]'));
    await click(byText("button", "Создать задачу"));
    const post = calls.find((c) => c.method === "POST" && c.url.endsWith("/eval/tasks"))!;
    expect(post.body).toMatchObject({ name: "Solo", annotators_required: 1 });
    await show(createElement(AnnotationPage), "kk");
    expect(document.body.textContent).toContain("келісімділігі өлшенбейді");
  });
  it.each((["ru", "kk"] as const).flatMap((locale) =>
    ["", "0", "-1", "21", "2.5", "1e2"].map((value) => ({ locale, value })),
  ))("refuses an invalid frozen BoQ sample size instead of substituting it ($locale, '$value')", async ({ locale, value }) => {
    taskRoutes();
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationPage), locale);
    await fill(document.querySelector('select[name="schema"]')!, "boq_v1");
    await fill(document.querySelector('input[name="task-name"]')!, "Synthetic exact sample");
    await click(document.querySelector('input[name="document"]'));
    const sample = document.querySelector<HTMLInputElement>('input[name="sample-pages"]')!;
    await fill(sample, value);
    await click(byText("button", copy.createTask));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    expect(document.activeElement).toBe(sample);
    expect(sample.value).toBe(value);
    expect(sample.getAttribute("aria-invalid")).toBe("true");
    const error = document.getElementById(sample.getAttribute("aria-describedby")!);
    expect(error?.textContent).toBe(locale === "ru"
      ? "Укажите целое число страниц от 1 до 20."
      : "Беттер санын 1-ден 20-ға дейінгі бүтін санмен көрсетіңіз.");
    // Correction preserves the other task settings and the selected document.
    await fill(sample, "3");
    expect(sample.getAttribute("aria-invalid")).toBe("false");
    await click(byText("button", copy.createTask));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({
      name: "Synthetic exact sample", document_ids: ["b1"], boq_sample_pages: 3,
    });
  });
  it.each([1, 2, 20])("preserves a valid BoQ sample size exactly (%s)", async (count) => {
    taskRoutes();
    await show(createElement(AnnotationPage));
    await fill(document.querySelector('select[name="schema"]')!, "boq_v1");
    await fill(document.querySelector('input[name="task-name"]')!, "Synthetic boundary sample");
    await click(document.querySelector('input[name="document"]'));
    await fill(document.querySelector('input[name="sample-pages"]')!, String(count));
    await click(byText("button", annotationCopy("ru").createTask));
    expect(calls.find((c) => c.method === "POST")!.body.boq_sample_pages).toBe(count);
  });
  for (const locale of ["ru", "kk"] as const) {
    for (const status of [401, 403, 404, 503]) {
      it(`${locale}: blocks task creation after document GET ${status} until an authoritative retry`, async () => {
        taskRoutes();
        const base = router;
        let failure = 0;
        router = (c) => c.url.includes("/projects/p1/documents") && failure
          ? { status: failure, body: { status: failure, title: "Unavailable" } } : base(c);
        await show(createElement(AnnotationPage), locale);
        const copy = annotationCopy(locale);
        await fill(document.querySelector('input[name="task-name"]')!, "Scoped task");
        await click(document.querySelector('input[name="document"]'));
        failure = status;
        await act(async () => { await client.refetchQueries({ queryKey: ["documents", "p1"] }); });
        await flush();
        const create = byText("button", copy.createTask) as HTMLButtonElement;
        expect(create.disabled).toBe(true);
        await act(async () => document.querySelector("form.ann-create")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
        expect(calls.some((c) => c.method === "POST")).toBe(false);
        failure = 503;
        await act(async () => { await client.refetchQueries({ queryKey: ["documents", "p1"] }); });
        await flush();
        expect(create.disabled).toBe(true);
        if (status !== 503) expect(document.querySelector('input[name="document"]')).toBeNull();
        failure = 0;
        await act(async () => { await client.refetchQueries({ queryKey: ["documents", "p1"] }); });
        await flush();
        expect(create.disabled).toBe(false);
        expect((document.querySelector('input[name="document"]') as HTMLInputElement).checked).toBe(true);
        await click(create);
        expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
        expect(calls.find((c) => c.method === "POST")!.body.document_ids).toEqual(["c1"]);
      });
    }
  }
  for (const locale of ["ru", "kk"] as const) {
    for (const fails of [false, true]) {
      it(`${locale}: freezes task settings and document selection until create ${fails ? "fails" : "succeeds"}`, async () => {
        taskRoutes();
        const copy = annotationCopy(locale);
        await show(createElement(AnnotationPage), locale);
        await fill(document.querySelector('select[name="schema"]')!, "boq_v1");
        await fill(document.querySelector('input[name="task-name"]')!, "Slow synthetic task");
        await fill(document.querySelector('input[name="sample-pages"]')!, "3");
        await click(document.querySelector('input[name="document"]'));
        let release!: () => void;
        const gate = new Promise<void>((resolve) => { release = resolve; });
        const send = vi.spyOn(annotationApi, "createTask").mockImplementation(async () => {
          await gate;
          if (fails) throw new Error("Synthetic unavailable");
          return { id: "created" } as Awaited<ReturnType<typeof annotationApi.createTask>>;
        });
        await click(byText("button", copy.createTask));
        let locked: boolean[] = [];
        try {
          locked = [...document.querySelectorAll(".ann-create input, .ann-create select, .ann-create button")].map((el) => el.matches(":disabled"));
          await act(async () => document.querySelector("form.ann-create")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
        } finally {
          await act(async () => { release(); await gate; });
          await flush();
        }
        expect(locked.length).toBeGreaterThan(8);
        expect(locked.every(Boolean)).toBe(true);
        expect(send).toHaveBeenCalledTimes(1);
        expect(send.mock.calls[0][0]).toMatchObject({ name: "Slow synthetic task", schema: "boq_v1", document_ids: ["b1"], boq_sample_pages: 3 });
        expect(document.querySelector('input[name="task-name"]')!.matches(":disabled")).toBe(false);
        expect((document.querySelector('input[name="task-name"]') as HTMLInputElement).value).toBe(fails ? "Slow synthetic task" : "");
        expect((document.querySelector('input[name="document"]') as HTMLInputElement).checked).toBe(fails);
        expect((document.querySelector('input[name="sample-pages"]') as HTMLInputElement).value).toBe("3");
      });
    }
  }
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract_v1", "boq_v1"] as const) {
      it(`${locale}/${schema}: serializes rapid task creation until list refresh settles`, async () => {
        taskRoutes();
        await show(createElement(AnnotationPage), locale);
        await fill(document.querySelector('select[name="schema"]')!, schema);
        await fill(document.querySelector('input[name="task-name"]')!, "  Synthetic rapid task  ");
        await click(document.querySelector('input[name="document"]'));
        let releasePost!: () => void, releaseList!: () => void;
        const postGate = new Promise<void>((resolve) => { releasePost = resolve; });
        const listGate = new Promise<void>((resolve) => { releaseList = resolve; });
        const send = vi.spyOn(annotationApi, "createTask").mockImplementation(async () => {
          await postGate;
          return { id: "created" } as Awaited<ReturnType<typeof annotationApi.createTask>>;
        });
        const originalTasks = annotationApi.tasks;
        const list = vi.spyOn(annotationApi, "tasks").mockImplementation(async () => { await listGate; return originalTasks(); });
        const form = document.querySelector("form.ann-create")!;
        const submit = () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
        try {
          await act(async () => { submit(); submit(); submit(); });
          await flush();
          expect(send).toHaveBeenCalledTimes(1);
          expect(send.mock.calls[0][0]).toMatchObject({ name: "Synthetic rapid task", project_id: "p1", schema, document_ids: [schema === "boq_v1" ? "b1" : "c1"] });
          await act(async () => { releasePost(); await postGate; });
          await flush();
          expect(list).toHaveBeenCalledTimes(1);
          expect(form.getAttribute("aria-busy")).toBe("true");
          await act(async () => { submit(); submit(); });
          expect(send).toHaveBeenCalledTimes(1);
        } finally {
          await act(async () => { releasePost(); releaseList(); });
          await flush();
        }
        expect(form.getAttribute("aria-busy")).toBe("false");
        await fill(document.querySelector('input[name="task-name"]')!, "Explicit next task");
        await click(document.querySelector('input[name="document"]'));
        await act(async () => { submit(); submit(); });
        await flush();
        expect(send).toHaveBeenCalledTimes(2);
        expect(send.mock.calls[1][0].name).toBe("Explicit next task");
      });
    }
    it(`${locale}: releases rapid task creation guard after failure and retains the retry draft`, async () => {
      taskRoutes();
      await show(createElement(AnnotationPage), locale);
      await fill(document.querySelector('input[name="task-name"]')!, "Retry task");
      await click(document.querySelector('input[name="document"]'));
      const send = vi.spyOn(annotationApi, "createTask")
        .mockRejectedValueOnce(new Error("Synthetic unavailable"))
        .mockResolvedValue({ id: "created" } as Awaited<ReturnType<typeof annotationApi.createTask>>);
      const form = document.querySelector("form.ann-create")!;
      const submit = () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      await act(async () => { submit(); submit(); });
      await flush();
      expect(send).toHaveBeenCalledTimes(1);
      expect(document.querySelector<HTMLInputElement>('input[name="task-name"]')!.value).toBe("Retry task");
      expect(document.querySelector<HTMLInputElement>('input[name="document"]')!.checked).toBe(true);
      await act(async () => { submit(); submit(); });
      await flush();
      expect(send).toHaveBeenCalledTimes(2);
      expect(send.mock.calls[1][0]).toEqual(send.mock.calls[0][0]);
    });
  }
  it.each(["ru", "kk"] as const)("protects task creation drafts until the POST is acknowledged (%s)", async (locale) => {
    taskRoutes();
    await show(createElement(AnnotationPage), locale);
    const unloading = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    expect(unloading()).toBe(false);
    // Frozen settings alone are work, even before a name/document is entered.
    await fill(host.querySelector('select[name="mode"]')!, "assisted");
    expect(unloading()).toBe(true);
    await fill(host.querySelector('select[name="mode"]')!, "blind");
    expect(unloading()).toBe(false);
    await fill(host.querySelector('input[name="task-name"]')!, "Synthetic unsaved task");
    await click(host.querySelector('input[name="document"]'));
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const link = host.querySelector('a[href="/research/annotation/guidelines"]')!;
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    link.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    expect(confirm).toHaveBeenCalledExactlyOnceWith(annotationCopy(locale).leaveUnsaved);
    expect(host.querySelector<HTMLInputElement>('input[name="task-name"]')!.value).toBe("Synthetic unsaved task");
    expect(calls.some((call) => call.method === "POST")).toBe(false);
    await fill(host.querySelector('select[name="mode"]')!, "assisted");
    const send = vi.spyOn(annotationApi, "createTask")
      .mockRejectedValueOnce(new Error("Synthetic unavailable"))
      .mockResolvedValue({ id: "created" } as Awaited<ReturnType<typeof annotationApi.createTask>>);
    await click(byText("button", annotationCopy(locale).createTask));
    expect(unloading()).toBe(true);
    await click(byText("button", annotationCopy(locale).createTask));
    expect(send).toHaveBeenCalledTimes(2);
    expect(unloading()).toBe(false);
    // Retained settings are the new clean baseline; a new edit protects again.
    expect(host.querySelector<HTMLSelectElement>('select[name="mode"]')!.value).toBe("assisted");
    await fill(host.querySelector('input[name="guideline"]')!, "ag-next");
    expect(unloading()).toBe(true);
    await fill(host.querySelector('input[name="guideline"]')!, "ag-1");
    expect(unloading()).toBe(false);
  });
  it.each(["ru", "kk"] as const)("releases creation departure protection after acknowledged POST despite failed list refresh (%s)", async (locale) => {
    taskRoutes();
    const original = router;
    let created = false;
    router = (call) => {
      if (call.method === "POST") created = true;
      if (created && call.method === "GET" && call.url.endsWith("/eval/tasks")) return { status: 503, body: { status: 503, title: "Unavailable" } };
      return original(call);
    };
    await show(createElement(AnnotationPage), locale);
    await fill(host.querySelector('input[name="task-name"]')!, "Synthetic acknowledged task");
    await click(host.querySelector('input[name="document"]'));
    await click(byText("button", annotationCopy(locale).createTask));
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(1);
    expect(client.getQueryState(["annotation-tasks"])?.status).toBe("error");
    expect(host.querySelector<HTMLInputElement>('input[name="task-name"]')!.value).toBe("");
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(false);
  });
  it("refuses to create without documents", async () => {
    taskRoutes();
    await show(createElement(AnnotationPage));
    await fill(document.querySelector('input[name="task-name"]')!, "X");
    await click(byText("button", "Создать задачу"));
    expect(document.body.textContent).toContain("Выберите хотя бы один документ.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
  for (const locale of ["ru", "kk"] as const) {
    for (const fails of [false, true]) {
      it(`${locale}: keeps the submitted project visible when the workspace changes during create ${fails ? "failure" : "success"}`, async () => {
        taskRoutes();
        client.setQueryData(["documents", "p2"], [{ ...docs[0], id: "c2", project_id: "p2", filename_original: "second-project.pdf" }]);
        const render = (projectId: string) => show(createElement(CreateTask, { projectId, projects: workspace.projects }), locale);
        await render("p1");
        await fill(document.querySelector('input[name="task-name"]')!, "Project-bound task");
        await click(document.querySelector('input[name="document"]'));
        let release!: () => void;
        const gate = new Promise<void>((resolve) => { release = resolve; });
        const send = vi.spyOn(annotationApi, "createTask").mockImplementation(async () => {
          await gate;
          if (fails) throw new Error("Synthetic unavailable");
          return { id: "created" } as Awaited<ReturnType<typeof annotationApi.createTask>>;
        });
        await click(byText("button", annotationCopy(locale).createTask));
        let pendingProject: string | undefined;
        let pendingDocuments: string[] = [];
        try {
          await render("p2");
          pendingProject = document.querySelector<HTMLSelectElement>('select[name="project"]')!.value;
          pendingDocuments = [...document.querySelectorAll<HTMLInputElement>('input[name="document"]:checked')].map((el) => el.value);
        } finally {
          await act(async () => { release(); await gate; });
          await flush();
        }
        expect(send).toHaveBeenCalledTimes(1);
        expect(send.mock.calls[0][0]).toMatchObject({ project_id: "p1", document_ids: ["c1"] });
        expect(pendingProject).toBe("p1");
        expect(pendingDocuments).toEqual(["c1"]);
        expect(document.querySelector<HTMLSelectElement>('select[name="project"]')!.value).toBe("p1");
        expect(document.querySelector<HTMLInputElement>('input[name="task-name"]')!.value).toBe(fails ? "Project-bound task" : "");
        expect(document.querySelector<HTMLInputElement>('input[value="c1"]')!.checked).toBe(fails);
        // The form remains free to explicitly choose another project after completion.
        await fill(document.querySelector('select[name="project"]')!, "p2");
        expect(document.querySelector<HTMLInputElement>('input[value="c2"]')!.checked).toBe(false);
        expect(document.querySelector('input[value="c1"]')).toBeNull();
      });
    }
  }
});

describe("task detail and assignment", () => {
  const detail: TaskDetail = {
    id: "t1", name: "Pilot 1", project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open", boq_sample_pages: 2,
    created_at: "2026-11-11T10:00:00Z", progress: { docs: 1, labelled_by_A: 0, labelled_by_B: 0, disputed: 0, resolved: 0 },
    documents: [{ document_id: "d1", filename: "contract_ru.pdf", doc_type: "contract", pages: 3, sampled_pages: null, assignments: [{ id: "a1", document_id: "d1", annotator: "Bek", role: "B", submitted: false, created_at: "2026-11-11T10:00:00Z" }], status: "in_progress" }],
  };
  it.each(["ru", "kk"] as const)("localizes document kinds and safely labels unknown wire values (%s)", async (locale) => {
    const t = dictionaries[locale];
    const kinds = ["contract", "boq", "future_document_kind"];
    client.setQueryData(["annotation-task", "t1"], {
      ...detail, documents: kinds.map((doc_type, i) => ({
        ...detail.documents[0], document_id: `d${i}`, filename: `synthetic-${i}.pdf`, doc_type,
      })),
    });
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    const types = [...document.querySelectorAll("tbody tr td:first-child .muted")].map((node) => node.textContent);
    expect(types).toEqual([t.projects.contract, t.projects.boq, t.ui.unknownDocType]);
    expect(document.querySelector("tbody")?.textContent).not.toContain("future_document_kind");
    expect(calls.some((call) => call.method === "POST")).toBe(false);
  });
  it.each(["ru", "kk"] as const)("supports manual keyboard tab navigation without discarding the active draft (%s)", async (locale) => {
    client.setQueryData(["annotation-task", "t1"], detail);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    const tabs = [...document.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1, -1]);
    const name = document.querySelector<HTMLInputElement>('input[name="annotator"]')!;
    await fill(name, "Unsaved name");
    tabs[0].focus();
    const press = async (key: string, from: number, to: number) => {
      const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
      await act(async () => tabs[from].dispatchEvent(event));
      expect(event.defaultPrevented).toBe(true);
      expect(document.activeElement).toBe(tabs[to]);
      expect(tabs.map((tab) => tab.tabIndex)).toEqual(tabs.map((_, i) => i === to ? 0 : -1));
      expect(tabs[0].getAttribute("aria-selected")).toBe("true");
      expect(document.querySelector('input[name="annotator"]')).toBe(name);
      expect(name.value).toBe("Unsaved name");
    };
    await press("ArrowRight", 0, 1);
    await press("End", 1, 2);
    await press("ArrowRight", 2, 0);
    await press("ArrowLeft", 0, 2);
    await press("Home", 2, 0);
    expect(document.querySelector<HTMLElement>('[role="tabpanel"]')!.tabIndex).toBe(0);
    expect(calls.some((call) => call.method === "POST")).toBe(false);
  });
  it.each(["ru", "kk"] as const)("makes an explicitly activated tab the sole tab stop and labels the focusable panel (%s)", async (locale) => {
    client.setQueryData(["annotation-task", "t1"], detail);
    router = (c) => c.url.endsWith("/disputes") ? { body: [] } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    const tabs = [...document.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
    await click(tabs[1]);
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([-1, 0, -1]);
    expect(tabs.map((tab) => tab.getAttribute("aria-selected"))).toEqual(["false", "true", "false"]);
    const panel = document.querySelector<HTMLElement>('[role="tabpanel"]:not([hidden])')!;
    expect(panel.id).toBe(tabs[1].getAttribute("aria-controls"));
    expect(panel.getAttribute("aria-labelledby")).toBe(tabs[1].id);
    expect(panel.tabIndex).toBe(0);
  });
  it.each(["ru", "kk"] as const)("resets a previous task's language filter on cached navigation (%s)", async (locale) => {
    const first: TaskDetail = { ...detail, documents: [{ ...detail.documents[0], language: "ru" }] };
    const second: TaskDetail = { ...detail, id: "t2", documents: [{ ...detail.documents[0], document_id: "d2", filename: "second.pdf", language: "kk" }] };
    client.setQueryData(["annotation-task", "t1"], first);
    client.setQueryData(["annotation-task", "t2"], second);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(document.querySelector('select[name="document-language"]')!, "ru");
    await show(createElement(AnnotationTaskPage, { taskId: "t2" }), locale);
    expect((document.querySelector('select[name="document-language"]') as HTMLSelectElement).value).toBe("");
    expect(document.querySelector("tbody")?.textContent).toContain("second.pdf");
  });
  it.each(["ru", "kk"] as const)("isolates pending assignments and late errors from a newly opened task (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    let fail!: (error: Error) => void;
    const assign = vi.spyOn(annotationApi, "assign").mockImplementation(() => new Promise((_resolve, reject) => { fail = reject; }));
    client.setQueryData(["annotation-task", "t1"], detail);
    client.setQueryData(["annotation-task", "t2"], { ...detail, id: "t2" });
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(document.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    expect(assign).toHaveBeenCalledWith("t1", { document_id: "d1", annotator: "Aida", role: "A" });
    expect(byText("button", `${copy.assignAs} A`).hasAttribute("disabled")).toBe(true);
    await show(createElement(AnnotationTaskPage, { taskId: "t2" }), locale);
    expect(byText("button", `${copy.assignAs} A`).hasAttribute("disabled")).toBe(false);
    expect((document.querySelector('input[name="annotator"]') as HTMLInputElement).value).toBe("Aida");
    await act(async () => fail(new Error("Previous task failed")));
    await flush();
    expect(document.querySelector('[role="alert"]')).toBeNull();
    expect(byText("button", `${copy.assignAs} A`).hasAttribute("disabled")).toBe(false);
  });
  it.each(["ru", "kk"] as const)("retains task draft name, filter and focus after failed task refresh (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    let status = 200;
    router = (c) => c.url.endsWith("/eval/tasks/t1") ? { status, body: status === 200 ? { ...detail, documents: [{ ...detail.documents[0], language: "ru" }] } : { status, title: "Unavailable" } } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    const name = document.querySelector<HTMLInputElement>('input[name="annotator"]')!;
    await fill(name, "Unsaved annotator");
    await fill(document.querySelector('select[name="document-language"]')!, "ru");
    name.focus();
    status = 503;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", "t1"] }); });
    await flush();
    expect(document.querySelector('input[name="annotator"]')).toBe(name);
    expect(name.value).toBe("Unsaved annotator");
    expect(document.activeElement).toBe(name);
    expect((document.querySelector('select[name="document-language"]') as HTMLSelectElement).value).toBe("ru");
    expect(byText("button", `${copy.assignAs} A`).matches(":disabled")).toBe(true);
    await click(byText("button", `${copy.assignAs} A`));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    expect(document.body.textContent).toContain(copy.taskRefreshFailed);
    status = 200;
    await click(byText("button", copy.refresh));
    expect(document.querySelector('input[name="annotator"]')).toBe(name);
    expect(byText("button", `${copy.assignAs} A`).matches(":disabled")).toBe(false);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [401, 403, 404].map((status) => ({ locale, status }))))("hides refused task snapshot through retry failure ($status, $locale)", async ({ locale, status: refusedStatus }) => {
    const copy = annotationCopy(locale);
    let status = 200;
    router = (c) => c.url.endsWith("/eval/tasks/t1") ? { status, body: status === 200 ? detail : { status, title: "Unavailable" } } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    for (const failure of [refusedStatus, 503]) {
      status = failure;
      await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", "t1"] }); });
      await flush();
      expect(document.body.textContent).not.toContain(detail.name);
      expect(document.body.textContent).not.toContain("contract_ru.pdf");
      expect(document.querySelector('input[name="annotator"]')).toBeNull();
    }
    status = 200;
    await click(byText("button", copy.refresh));
    expect(document.body.textContent).toContain(detail.name);
  });
  it.each(["ru", "kk"] as const)("blocks metric computation after parent task read fails (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    let status = 200;
    router = (c) => c.url.endsWith("/eval/tasks/t1") ? { status, body: status === 200 ? detail : { status, title: "Unavailable" } } : c.url.endsWith("/scores") ? { body: [] } : c.url.endsWith("/agreement") ? { body: { fields: [] } } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await click(byText("button", copy.sectionMetrics));
    const filter = document.querySelector<HTMLSelectElement>('select[name="method-filter"]')!;
    await fill(filter, "rule");
    status = 503;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", "t1"] }); });
    await flush();
    expect(document.querySelector('select[name="method-filter"]')).toBe(filter);
    expect(filter.value).toBe("rule");
    expect(byText("button", copy.computeMetrics).matches(":disabled")).toBe(true);
    await click(byText("button", copy.computeMetrics));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    status = 200;
    await click(byText("button", copy.refresh));
    expect(byText("button", copy.computeMetrics).matches(":disabled")).toBe(false);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) =>
    ["same", "other-role", "other-document"].map((target) => ({ locale, target })),
  ))("serializes rapid assignments through the refreshed task ($target, $locale)", async ({ locale, target }) => {
    const initial: TaskDetail = { ...detail, documents: [
      { ...detail.documents[0], assignments: [] },
      { ...detail.documents[0], document_id: "d2", filename: "second.pdf", assignments: [] },
    ] };
    client.setQueryData(["annotation-task", "t1"], initial);
    let releasePost!: () => void, releaseRead!: () => void;
    const postGate = new Promise<void>((resolve) => { releasePost = resolve; });
    const readGate = new Promise<void>((resolve) => { releaseRead = resolve; });
    const send = vi.spyOn(annotationApi, "assign").mockImplementation(async () => {
      await postGate;
      return { id: "new-a", document_id: "d1", annotator: "Aida", role: "A", submitted: false, created_at: detail.created_at };
    });
    const read = vi.spyOn(annotationApi, "task").mockImplementation(async () => {
      await readGate;
      return { ...initial, documents: [
        { ...initial.documents[0], assignments: [{ id: "new-a", document_id: "d1", annotator: "Aida", role: "A", submitted: false, created_at: detail.created_at }] },
        initial.documents[1],
      ] };
    });
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "  Aida  ");
    const buttons = [...host.querySelectorAll<HTMLButtonElement>("tbody button")];
    const second = target === "same" ? buttons[0] : target === "other-role" ? buttons[1] : buttons[2];
    try {
      // Both activations precede React Query's pending render.
      await act(async () => { buttons[0].click(); second.click(); });
      await flush();
      expect(send).toHaveBeenCalledTimes(1);
      expect(send).toHaveBeenCalledWith("t1", { document_id: "d1", annotator: "Aida", role: "A" });
      // Name edits are the next assignment's draft, not the in-flight identity.
      await fill(host.querySelector('input[name="annotator"]')!, "Bek");
      await act(async () => { releasePost(); await postGate; });
      await flush();
      expect(read).toHaveBeenCalledTimes(1);
      expect(buttons.every((button) => button.matches(":disabled"))).toBe(true);
      await click(buttons[1]);
      expect(send).toHaveBeenCalledTimes(1);
    } finally {
      await act(async () => { releasePost(); releaseRead(); await Promise.all([postGate, readGate]); });
      await flush();
    }
    expect(host.querySelector('a[href*="annotator=Aida&role=A"]')).not.toBeNull();
    expect(buttons[0].matches(":disabled")).toBe(true);
    expect(buttons[1].matches(":disabled")).toBe(false);
    await click(buttons[1]);
    expect(send).toHaveBeenCalledTimes(2);
    expect(send.mock.calls[1]).toEqual(["t1", { document_id: "d1", annotator: "Bek", role: "B" }]);
  });
  it.each(["ru", "kk"] as const)("retains acknowledged assignment when follow-up GET fails (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    client.setQueryData(["annotation-task", "t1"], detail);
    client.setQueryData(["annotation-task", "other"], { ...detail, id: "other" });
    const assignment = { id: "confirmed-a", document_id: "d1", annotator: "Aida", role: "A" as const, submitted: false, created_at: detail.created_at };
    const send = vi.spyOn(annotationApi, "assign").mockResolvedValue(assignment);
    const read = vi.spyOn(annotationApi, "task").mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic unavailable" }));
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    expect(read).toHaveBeenCalledExactlyOnceWith("t1");
    expect(host.querySelector('a[href*="annotator=Aida&role=A"]')).not.toBeNull();
    expect(host.querySelector('a[href*="annotator=Bek&role=B"]')).not.toBeNull();
    expect(host.textContent).toContain(copy.taskRefreshFailed);
    expect(host.querySelector("[data-assignment-uncertain]")).toBeNull();
    expect(client.getQueryData<TaskDetail>(["annotation-task", "other"])?.documents[0].assignments).toEqual(detail.documents[0].assignments);
    await click(byText("button", `${copy.assignAs} A`));
    expect(send).toHaveBeenCalledTimes(1);
    read.mockResolvedValue({ ...detail, documents: [{ ...detail.documents[0], assignments: [...detail.documents[0].assignments, assignment] }] });
    await click(byText("button", copy.refresh));
    expect(host.textContent).not.toContain(copy.taskRefreshFailed);
    expect(host.querySelector('a[href*="annotator=Aida&role=A"]')).not.toBeNull();
    expect(send).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("late assignment acknowledgement preserves newer submitted state (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    client.setQueryData(["annotation-task", "t1"], detail);
    let resolve!: (value: Awaited<ReturnType<typeof annotationApi.assign>>) => void;
    vi.spyOn(annotationApi, "assign").mockImplementation(() => new Promise((done) => { resolve = done; }));
    const assignment = { id: "confirmed-a", document_id: "d1", annotator: "Aida", role: "A" as const, submitted: false, created_at: detail.created_at };
    const submitted = { ...assignment, submitted: true };
    const newer = { ...detail, documents: [{ ...detail.documents[0], assignments: [...detail.documents[0].assignments, submitted] }] };
    const read = vi.spyOn(annotationApi, "task").mockResolvedValue(newer);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    // A different tab submitted while the earlier assignment response was delayed.
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", "t1"], exact: true }); });
    await flush();
    read.mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic unavailable" }));
    await act(async () => { resolve(assignment); });
    await flush();
    expect(client.getQueryData<TaskDetail>(["annotation-task", "t1"])?.documents[0].assignments).toEqual(newer.documents[0].assignments);
    expect([...host.querySelectorAll(".ann-assignment")].find((node) => node.textContent?.includes("Aida"))?.textContent).toContain(copy.submittedMark);
    expect(host.querySelector('a[href*="annotator=Aida&role=A"]')).not.toBeNull();
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [401, 403, 404].map((status) => ({ locale, status }))))("late assignment acknowledgement cannot revive refused task ($locale, $status)", async ({ locale, status }) => {
    const copy = annotationCopy(locale);
    client.setQueryData(["annotation-task", "t1"], detail);
    let resolve!: (value: Awaited<ReturnType<typeof annotationApi.assign>>) => void;
    const send = vi.spyOn(annotationApi, "assign").mockImplementation(() => new Promise((done) => { resolve = done; }));
    const read = vi.spyOn(annotationApi, "task").mockRejectedValue(new ApiError(status, { status, title: "Synthetic refusal" }));
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", "t1"], exact: true }); });
    await flush();
    read.mockRejectedValue(new ApiError(503, { status: 503, title: "Synthetic unavailable" }));
    await act(async () => { resolve({ id: "confirmed-a", document_id: "d1", annotator: "Aida", role: "A", submitted: false, created_at: detail.created_at }); });
    await flush();
    expect(host.querySelector("tbody")).toBeNull();
    expect(host.querySelector('a[href*="/work?"]')).toBeNull();
    expect(send).toHaveBeenCalledTimes(1);
    expect(client.getQueryData<TaskDetail>(["annotation-task", "t1"])?.documents[0].assignments).toEqual(detail.documents[0].assignments);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) =>
    ["transport", "decode", "server", "timeout", "read-failed", "not-committed"].map((failure) => ({ locale, failure })),
  ))("refreshes uncertain assignment publication without replay ($locale, $failure)", async ({ locale, failure }) => {
    const copy = annotationCopy(locale);
    const initial: TaskDetail = { ...detail, documents: [{ ...detail.documents[0], assignments: [] }] };
    client.setQueryData(["annotation-task", "t1"], initial);
    client.setQueryData(["annotation-task", "other"], { ...initial, id: "other" });
    let persisted = initial;
    let refuseRead = failure === "read-failed";
    const read = vi.spyOn(annotationApi, "task").mockImplementation(async () => {
      if (refuseRead) throw new ApiError(503, { status: 503, title: "Synthetic read unavailable" });
      return persisted;
    });
    const assignment = { id: "maybe-assigned", document_id: "d1", annotator: "Aida", role: "A" as const, submitted: false, created_at: detail.created_at };
    const send = vi.spyOn(annotationApi, "assign").mockImplementationOnce(async () => {
      if (failure !== "not-committed") persisted = { ...initial, documents: [{ ...initial.documents[0], assignments: [assignment] }] };
      if (failure === "server" || failure === "timeout") {
        const status = failure === "server" ? 503 : 408;
        throw new ApiError(status, { status, title: "Synthetic lost response" });
      }
      if (failure === "decode") throw new SyntaxError("Synthetic truncated response");
      throw new TypeError("Synthetic response lost");
    }).mockResolvedValue(assignment);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    expect(read).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledTimes(1);
    expect(host.querySelector("[data-assignment-uncertain]")?.textContent).toContain(copy.assignmentOutcomeUnknown);
    expect(host.querySelector<HTMLInputElement>('input[name="annotator"]')?.value).toBe("Aida");
    expect(client.getQueryState(["annotation-task", "other"])?.isInvalidated).toBe(false);
    if (failure === "read-failed") expect(byText("button", `${copy.assignAs} A`).matches(":disabled")).toBe(true);
    refuseRead = false;
    await click(host.querySelector("[data-assignment-uncertain] button"));
    expect(read).toHaveBeenCalledTimes(2);
    expect(send).toHaveBeenCalledTimes(1);
    // A successful GET shows current assignments, not an acknowledgement of POST.
    expect(host.querySelector("[data-assignment-uncertain]")).not.toBeNull();
    if (failure === "not-committed") {
      await click(byText("button", `${copy.assignAs} A`));
      expect(send).toHaveBeenCalledTimes(2);
      expect(host.querySelector("[data-assignment-uncertain]")).toBeNull();
    } else {
      expect(host.querySelector('a[href*="annotator=Aida&role=A"]')).not.toBeNull();
      expect(byText("button", `${copy.assignAs} A`).matches(":disabled")).toBe(true);
      // Acknowledging a different role must not erase the earlier uncertainty.
      await fill(host.querySelector('input[name="annotator"]')!, "Bek");
      await click(byText("button", `${copy.assignAs} B`));
      expect(host.querySelector("[data-assignment-uncertain]")).not.toBeNull();
    }
  });
  it.each((["ru", "kk"] as const).flatMap((locale) =>
    ["role-taken", "annotator-already-assigned"].flatMap((conflict) =>
      [false, true].map((readFailed) => ({ locale, conflict, readFailed }))),
  ))("refreshes concurrent assignment conflicts without replay ($locale, $conflict, failed GET=$readFailed)", async ({ locale, conflict, readFailed }) => {
    const copy = annotationCopy(locale);
    const initial: TaskDetail = { ...detail, documents: [{ ...detail.documents[0], assignments: [] }] };
    client.setQueryData(["annotation-task", "t1"], initial);
    client.setQueryData(["annotation-task", "other"], { ...initial, id: "other" });
    const assignment = {
      id: "external-assignment", document_id: "d1", annotator: conflict === "role-taken" ? "Bek" : "Aida",
      role: conflict === "role-taken" ? "A" as const : "B" as const, submitted: false, created_at: detail.created_at,
    };
    const current: TaskDetail = { ...initial, documents: [{ ...initial.documents[0], assignments: [assignment] }] };
    let refuseRead = readFailed;
    const read = vi.spyOn(annotationApi, "task").mockImplementation(async () => {
      if (refuseRead) throw new ApiError(503, { status: 503, title: "Synthetic unavailable" });
      return current;
    });
    const send = vi.spyOn(annotationApi, "assign").mockRejectedValue(new ApiError(409, {
      status: 409, title: "Synthetic conflict", type: `urn:qurylys:${conflict}`,
    }));
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    expect(read).toHaveBeenCalledExactlyOnceWith("t1");
    expect(send).toHaveBeenCalledTimes(1);
    expect(host.querySelector("[data-assignment-uncertain]")).toBeNull();
    expect(host.querySelector('[role="alert"]')?.textContent).toContain(conflict === "role-taken" ? copy.errRoleTaken : copy.errSameAnnotator);
    expect(host.querySelector<HTMLInputElement>('input[name="annotator"]')?.value).toBe("Aida");
    expect(client.getQueryState(["annotation-task", "other"])?.isInvalidated).toBe(false);
    if (readFailed) {
      expect(byText("button", `${copy.assignAs} A`).matches(":disabled")).toBe(true);
      await click(byText("button", `${copy.assignAs} A`));
      expect(send).toHaveBeenCalledTimes(1);
      refuseRead = false;
      await click(byText("button", copy.refresh));
      expect(read).toHaveBeenCalledTimes(2);
    }
    const row = host.querySelector("tbody tr")!;
    expect(row.querySelector(`a[href*="annotator=${assignment.annotator}&role=${assignment.role}"]`)).not.toBeNull();
    expect(byText("button", `${copy.assignAs} ${assignment.role}`).matches(":disabled")).toBe(true);
    expect(send).toHaveBeenCalledTimes(1);
    expect(host.querySelector<HTMLInputElement>('input[name="annotator"]')?.value).toBe("Aida");
  });
  it.each(["ru", "kk"] as const)("does not refresh after definite assignment refusal (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    client.setQueryData(["annotation-task", "t1"], detail);
    const read = vi.spyOn(annotationApi, "task");
    vi.spyOn(annotationApi, "assign").mockRejectedValue(new ApiError(422, { status: 422, title: "Synthetic refusal" }));
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    expect(read).not.toHaveBeenCalled();
    expect(host.querySelector("[data-assignment-uncertain]")).toBeNull();
  });
  it.each(["ru", "kk"] as const)("releases the assignment guard after failure (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    client.setQueryData(["annotation-task", "t1"], detail);
    vi.spyOn(annotationApi, "task").mockResolvedValue(detail);
    const send = vi.spyOn(annotationApi, "assign")
      .mockRejectedValueOnce(new ApiError(503, { status: 503, title: "Unavailable" }))
      .mockRejectedValueOnce(new ApiError(409, { status: 409, title: "Conflict" }));
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await fill(host.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", `${copy.assignAs} A`));
    expect(host.querySelector('[role="alert"]')).not.toBeNull();
    expect(host.querySelector<HTMLInputElement>('input[name="annotator"]')!.value).toBe("Aida");
    await fill(host.querySelector('input[name="annotator"]')!, "Bek");
    await click(byText("button", `${copy.assignAs} A`));
    expect(send).toHaveBeenCalledTimes(2);
    expect(send.mock.calls[1][1].annotator).toBe("Bek");
  });
  it.each(["ru", "kk"] as const)("focuses and describes the missing assignment name (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    client.setQueryData(["annotation-task", "t1"], detail);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    const name = host.querySelector<HTMLInputElement>('input[name="annotator"]')!;
    await fill(name, "   ");
    const assign = byText("button", `${copy.assignAs} A`);
    assign.focus();
    await click(assign);
    expect(document.activeElement).toBe(name);
    expect(name.getAttribute("aria-invalid")).toBe("true");
    const error = document.getElementById(name.getAttribute("aria-describedby") ?? "");
    expect(error?.textContent).toBe(copy.nameRequiredAssign);
    expect(calls.some((call) => call.method === "POST")).toBe(false);
    await fill(name, "Synthetic annotator");
    expect(name.getAttribute("aria-invalid")).toBe("false");
    expect(name.hasAttribute("aria-describedby")).toBe(false);
    expect(host.textContent).not.toContain(copy.nameRequiredAssign);
  });
  it("assigns A with the typed name, remembers it, and links to the workspace of an existing assignment", async () => {
    router = (c) => c.method === "GET" && c.url.endsWith("/eval/tasks/t1") ? { body: detail } : c.method === "POST" ? { status: 201, body: {} } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }));
    await click(byText("button", "Назначить A"));
    expect(document.body.textContent).toContain("Введите имя разметчика.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await fill(document.querySelector('input[name="annotator"]')!, "  Aida ");
    await click(byText("button", "Назначить A"));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ document_id: "d1", annotator: "Aida", role: "A" });
    expect(localStorage.getItem("qurylys-annotator-name")).toBe("Aida");
    expect(byText("button", "Назначить B").hasAttribute("disabled")).toBe(true);
    expect(document.querySelector('a[href*="/work?document=d1&annotator=Bek&role=B"]')).not.toBeNull();
  });
  it("hides the B assign button and B row for single-annotator tasks", async () => {
    const single: TaskDetail = { ...detail, annotators_required: 1, documents: [{ ...detail.documents[0], assignments: [] }] };
    router = (c) => c.method === "GET" && c.url.endsWith("/eval/tasks/t1") ? { body: single } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }));
    expect(byText("button", "Назначить A")).toBeTruthy();
    expect([...document.querySelectorAll("button")].some((b) => b.textContent?.trim() === "Назначить B")).toBe(false);
  });
  it("still works when localStorage throws", async () => {
    vi.stubGlobal("localStorage", { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("denied"); } });
    router = (c) => c.method === "GET" && c.url.endsWith("/eval/tasks/t1") ? { body: detail } : c.method === "POST" ? { status: 201, body: {} } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }));
    await fill(document.querySelector('input[name="annotator"]')!, "Aida");
    await click(byText("button", "Назначить A"));
    expect(calls.some((c) => c.method === "POST")).toBe(true);
  });
  it("shows a localized not-assigned error from the workspace", async () => {
    router = (c) => FORM_URL.test(c.url) ? { status: 403, body: { type: "https://x/problems/not-assigned", title: "Annotator is not assigned", status: 403 } } : undefined;
    await show(workspaceEl());
    expect(document.body.textContent).toContain("не назначен на документ с этой ролью");
  });
});

describe("workspace identity transitions", () => {
  const original = { taskId: "t1", documentId: "d1", annotator: "Aida", role: "A" as const };
  const destinations = [
    { ...original, taskId: "t2" },
    { ...original, documentId: "d2" },
    { ...original, annotator: "Bek" },
    { ...original, role: "B" as const },
  ];
  for (const locale of ["ru", "kk"] as const) {
    it.each(destinations)(`isolates draft, evidence and delayed saves on identity change (${locale}): %j`, async (destination) => {
      const copy = annotationCopy(locale);
      let resolveSave!: (value: { saved: never[]; submitted: boolean }) => void;
      const save = vi.spyOn(annotationApi, "saveLabels").mockImplementationOnce(() => new Promise((resolve) => { resolveSave = resolve; }));
      router = (call) => {
        if (call.method === "POST" && call.url.endsWith("/labels")) return { status: 201, body: { saved: [], submitted: false } };
        if (call.url.includes("/form?")) {
          const parts = new URL(call.url, "http://localhost").pathname.split("/");
          return { body: contractForm({ task_id: parts[5], document_id: parts[7] }) };
        }
        if (/\/documents\/d[12]$/.test(call.url)) {
          const id = call.url.endsWith("d1") ? "d1" : "d2";
          return { body: { id, project_id: "p1", filename_original: `${id}.pdf`, page_count: 3, doc_type: "contract", status: "COMPLETED" } };
        }
        return undefined;
      };
      // A cached destination skips loading, so editor identity must reset itself.
      client.setQueryData(["annotation-form", destination.taskId, destination.documentId, destination.annotator, destination.role], contractForm({ task_id: destination.taskId, document_id: destination.documentId }));
      await show(createElement(AnnotationWorkspace, original), locale);
      await fill(unit("contract_number|"), "ORIGINAL-DRAFT");
      await act(async () => unit("contract_number|").focus());
      await click(document.querySelector("#mock-pick"));
      await click(byText("button", copy.saveDraft));
      expect(save).toHaveBeenCalledWith("t1", "d1", expect.objectContaining({ annotator: "Aida", role: "A", submit: false,
        labels: [expect.objectContaining({ raw_value: "ORIGINAL-DRAFT", evidence: { page_no: 3, bbox: [10, 20, 110, 60] } })],
      }));
      await show(createElement(AnnotationWorkspace, destination), locale);
      expect(unit("contract_number|").value).toBe("");
      expect(document.querySelector('[name="evidence-text"]')).toBeNull();
      expect(document.body.textContent).not.toContain(copy.saving);
      await fill(unit("contract_number|"), "DESTINATION-DRAFT");
      await act(async () => { resolveSave({ saved: [], submitted: false }); });
      await flush();
      expect(unit("contract_number|").value).toBe("DESTINATION-DRAFT");
      expect(document.body.textContent).not.toContain(copy.draftSaved);
      await click(byText("button", copy.saveDraft));
      expect(save).toHaveBeenLastCalledWith(destination.taskId, destination.documentId, expect.objectContaining({
        annotator: destination.annotator, role: destination.role,
        labels: [expect.objectContaining({ raw_value: "DESTINATION-DRAFT", evidence: null })],
      }));
    });
  }
});

describe("blind workspace", () => {
  const FORBIDDEN = /\/(fields|boq-lines|findings|validate|reviews|pages|jobs|chat)(\/|\?|$)/;
  it("never requests or renders extraction values, BoQ lines, findings or validation", async () => {
    formRoute(contractForm());
    await show(workspaceEl());
    expect(calls.length).toBeGreaterThan(0);
    for (const call of calls) expect(call.url, call.url).not.toMatch(FORBIDDEN);
    expect(calls.map((c) => c.url).sort()).toEqual([
      "/api/v1/documents/d1",
      "/api/v1/eval/tasks/t1/documents/d1/form?annotator=Aida&role=A",
    ]);
    expect(calls.every((c) => c.method === "GET")).toBe(true);
    expect(document.body.textContent).toContain("Слепой режим");
    expect(document.body.textContent).not.toContain("подсказка системы");
  });
  it("ignores system values even if a faulty server sent them for a blind task", async () => {
    formRoute(contractForm({ system: { extraction_run_id: "r", fields: [{ field_name: "customer", raw_value: "LEAKED-VALUE", normalized_value: "LEAKED-VALUE", confidence: 0.9, method: "rule" }], boq_lines: [] } }));
    await show(workspaceEl());
    expect(document.body.textContent).not.toContain("LEAKED-VALUE");
    expect(document.body.textContent).not.toContain("подсказка системы");
  });
  it("blind BoQ makes no BoQ-line request either", async () => {
    formRoute(boqForm());
    await show(workspaceEl());
    expect(calls.every((c) => !FORBIDDEN.test(c.url))).toBe(true);
    expect(document.body.textContent).not.toContain("Подсказки системы");
  });
  it("shows system values only in assisted mode and labels them as a hint", async () => {
    formRoute(contractForm({ mode: "assisted", system: { extraction_run_id: "r", fields: [{ field_name: "customer", raw_value: "ТОО «Пример»", normalized_value: "пример", confidence: 0.8, method: "rule" }], boq_lines: [] } }));
    await show(workspaceEl());
    const hint = document.querySelector("[data-system-hint]")!;
    expect(hint.textContent).toContain("подсказка системы");
    expect(hint.textContent).toContain("пример");
    expect((unit("customer|")).value).toBe("");
    await click(byText("button", "Взять подсказку"));
    expect(unit("customer|").value).toBe("ТОО «Пример»");
  });
  it("renders the form in KK", async () => {
    formRoute(contractForm());
    await show(workspaceEl(), "kk");
    expect(document.body.textContent).toContain("Шарт өрістері");
    expect(document.body.textContent).toContain("Құжатта жоқ / Нет в документе");
    expect(document.body.textContent).toContain("Белгілеуді тапсыру");
    expect(document.body.textContent).toContain("Жасырын режим");
  });
});

describe("workspace original metadata recovery", () => {
  for (const locale of ["ru", "kk"] as const) {
    it(`${locale}: retries an initially unavailable original without discarding labels`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      const base = router;
      let status = 503;
      router = (c) => c.url.endsWith("/documents/d1") && status !== 200
        ? { status, body: { status, title: "Unavailable" } } : base(c);
      await show(workspaceEl(), locale);
      expect(document.body.textContent).toContain(copy.pdfFailed);
      expect(document.body.textContent).not.toContain(copy.loadingDocument);
      const input = unit("contract_number|");
      await fill(input, "DRAFT-ORIGINAL");
      status = 200;
      await click(document.querySelector(".ann-pdf button"));
      expect(unit("contract_number|")).toBe(input);
      expect(input.value).toBe("DRAFT-ORIGINAL");
      expect(document.getElementById("mock-pick")).not.toBeNull();
      expect(document.body.textContent).not.toContain(copy.pdfFailed);
    });
    it(`${locale}: preserves draft, evidence and focus through transient metadata refresh failure`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      const base = router;
      let failed = false;
      router = (c) => c.url.endsWith("/documents/d1") && failed
        ? { status: 503, body: { status: 503, title: "Unavailable" } } : base(c);
      await show(workspaceEl(), locale);
      const input = unit("contract_number|");
      await fill(input, "DRAFT-METADATA");
      await act(async () => input.focus());
      await click(document.getElementById("mock-pick"));
      await act(async () => input.focus());
      failed = true;
      await act(async () => { await client.refetchQueries({ queryKey: ["document", "d1"] }); });
      await flush();
      expect(unit("contract_number|")).toBe(input);
      expect(input.value).toBe("DRAFT-METADATA");
      expect(document.activeElement).toBe(input);
      expect(document.getElementById("mock-pick")).not.toBeNull();
      expect(document.body.textContent).toContain(copy.documentRefreshFailed);
      expect((byText("button", copy.saveDraft) as HTMLButtonElement).disabled).toBe(true);
      await act(async () => document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
      expect(labelPosts()).toHaveLength(0);
      failed = false;
      await click(byText("button", copy.refresh));
      expect(unit("contract_number|")).toBe(input);
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()[0].body.labels[0]).toMatchObject({ raw_value: "DRAFT-METADATA", evidence: { page_no: 3, bbox: [10, 20, 110, 60] } });
    });
    for (const refused of [401, 403, 404]) {
      it(`${locale}: hides original and labels after metadata ${refused}, through a failed retry`, async () => {
        formRoute(contractForm());
        const base = router;
        let status = 200;
        router = (c) => c.url.endsWith("/documents/d1") && status !== 200
          ? { status, body: { status, title: "Unavailable" } } : base(c);
        await show(workspaceEl(), locale);
        expect(document.body.textContent).toContain("contract_ru.pdf");
        status = refused;
        await act(async () => { await client.refetchQueries({ queryKey: ["document", "d1"] }); });
        await flush();
        expect(document.body.textContent).not.toContain("contract_ru.pdf");
        expect(unit("contract_number|")).toBeNull();
        expect(document.getElementById("mock-pick")).toBeNull();
        status = 503;
        await act(async () => { await client.refetchQueries({ queryKey: ["document", "d1"] }); });
        await flush();
        expect(unit("contract_number|")).toBeNull();
        expect(document.getElementById("mock-pick")).toBeNull();
        status = 200;
        await click(byText("button", annotationCopy(locale).refresh));
        expect(document.body.textContent).toContain("contract_ru.pdf");
        expect(unit("contract_number|")).not.toBeNull();
      });
    }
  }
});

describe("workspace form refresh recovery", () => {
  for (const locale of ["ru", "kk"] as const) {
    it(`${locale}: retains draft, comment, source and focus after failed form refresh; blocks saves until GET succeeds`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      const base = router;
      let failed = false;
      router = (c) => FORM_URL.test(c.url) && failed ? { status: 503, body: { status: 503, title: "Unavailable" } } : base(c);
      await show(workspaceEl(), locale);
      const input = unit("contract_number|");
      await fill(input, "DRAFT-12");
      const comment = document.querySelector('textarea[name="comment-contract_number"]')!;
      await fill(comment, "Check the printed identifier");
      await act(async () => input.focus());
      await click(document.getElementById("mock-pick"));
      await act(async () => input.focus());
      failed = true;
      await act(async () => { await client.refetchQueries({ queryKey: ["annotation-form"] }); });
      await flush();
      expect(unit("contract_number|")).toBe(input);
      expect(input.value).toBe("DRAFT-12");
      expect(document.activeElement).toBe(input);
      expect((comment as HTMLTextAreaElement).value).toBe("Check the printed identifier");
      expect(document.body.textContent).toContain(copy.formRefreshFailed);
      expect((byText("button", copy.saveDraft) as HTMLButtonElement).disabled).toBe(true);
      await act(async () => document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
      expect(labelPosts()).toHaveLength(0);
      failed = false;
      await click(byText("button", copy.refresh));
      expect(unit("contract_number|")).toBe(input);
      expect(input.value).toBe("DRAFT-12");
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()[0].body.labels[0]).toMatchObject({ raw_value: "DRAFT-12", comment: "Check the printed identifier", evidence: { page_no: 3, bbox: [10, 20, 110, 60] } });
    });
    it(`${locale}: restores an initially failed form through the localized retry`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      const base = router;
      let failed = true;
      router = (c) => FORM_URL.test(c.url) && failed ? { status: 503, body: { status: 503, title: "Unavailable" } } : base(c);
      await show(workspaceEl(), locale);
      expect(unit("contract_number|")).toBeNull();
      failed = false;
      await click(byText("button", copy.refresh));
      expect(unit("contract_number|")).not.toBeNull();
    });
    it(`${locale}: a refused cached form stays hidden through a failed retry`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      const base = router;
      let status = 200;
      router = (c) => FORM_URL.test(c.url) && status !== 200 ? { status, body: { status, title: "Unavailable" } } : base(c);
      await show(workspaceEl(), locale);
      await fill(unit("contract_number|"), "PRIVATE-DRAFT");
      status = 403;
      await act(async () => { await client.refetchQueries({ queryKey: ["annotation-form"] }); });
      await flush();
      expect(unit("contract_number|")).toBeNull();
      status = 503;
      await click(byText("button", copy.refresh));
      expect(unit("contract_number|")).toBeNull();
      expect(document.body.textContent).not.toContain("PRIVATE-DRAFT");
      status = 200;
      await click(byText("button", copy.refresh));
      expect(unit("contract_number|")).not.toBeNull();
    });
    it(`${locale}: keeps final submission locked when its successful POST is followed by a failed GET`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      const base = router;
      let posted = false;
      router = (c) => {
        if (c.method === "POST" && c.url.includes("/labels")) { posted = true; return { status: 201, body: { saved: [], submitted: true } }; }
        return FORM_URL.test(c.url) && posted ? { status: 503, body: { status: 503, title: "Unavailable" } } : base(c);
      };
      await show(workspaceEl(), locale);
      for (const field of CONTRACT) await fill(unit(`${field}|`), "v");
      await click(byText("button", copy.submit));
      expect(unit("contract_number|")?.value).toBe("v");
      expect(document.querySelector("fieldset")?.disabled).toBe(true);
      expect(document.body.textContent).toContain(copy.submittedOk);
      expect(labelPosts()).toHaveLength(1);
    });
  }
});

describe("submit validation flow", () => {
  async function fillAll() {
    for (const [i, name] of CONTRACT.entries()) await fill(unit(`${name}|`), `v${i}`);
  }
  it("blocks an incomplete submit locally and lists every missing field without a request", async () => {
    formRoute(contractForm());
    await show(workspaceEl());
    await fill(unit("contract_number|"), "12-А");
    await click(byText("button", "Сдать разметку"));
    expect(labelPosts()).toHaveLength(0);
    const box = document.querySelector('[data-testid="missing-fields"]')!;
    expect(box.textContent).toContain("Не заполнено");
    expect(box.querySelectorAll("li")).toHaveLength(6);
    expect(box.textContent).toContain("Дата договора");
    expect(box.textContent).not.toContain("Номер договора");
    expect(unit("contract_date|").getAttribute("aria-invalid")).toBe("true");
  });
  it("sends not_present for flagged fields, omits blank ones from drafts, and submits when complete", async () => {
    formRoute(contractForm());
    await show(workspaceEl());
    await fill(unit("contract_number|"), "12-А");
    await click(byText("button", "Сохранить черновик"));
    expect(labelPosts()[0].body.submit).toBe(false);
    expect(labelPosts()[0].body.labels).toEqual([{ field_name: "contract_number", line_key: "", flag: "value", raw_value: "12-А", evidence: null, comment: null }]);
    await fillAll();
    const notPresent = [...document.querySelectorAll<HTMLElement>("button")].filter((b) => b.textContent === "Нет в документе / Құжатта жоқ");
    await click(notPresent[5]);
    await click(byText("button", "Сдать разметку"));
    const final = labelPosts().at(-1)!.body;
    expect(final).toMatchObject({ annotator: "Aida", role: "A", submit: true });
    expect(final.labels).toHaveLength(7);
    expect(final.labels.find((l: { field_name: string }) => l.field_name === "currency")).toMatchObject({ flag: "not_present", raw_value: null });
    expect(document.body.textContent).toContain("Разметка сдана");
    expect(document.querySelector('[data-testid="missing-fields"]')).toBeNull();
  });
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract_v1", "boq_v1"] as const) {
      it(`${locale}: rejects clearing a saved ${schema} draft value instead of silently keeping it`, async () => {
        const copy = annotationCopy(locale);
        const field = schema === "contract_v1" ? "contract_number" : "item_code";
        const line = schema === "contract_v1" ? "" : "p2:r1";
        const form = schema === "contract_v1" ? contractForm : boqForm;
        formRoute(form({ labels: [{
          id: "saved-1", document_id: "d1", annotator: "Aida", role: "A", field_name: field, line_key: line,
          flag: "value", raw_value: "SAVED-12", canonical_value: "SAVED-12", evidence: null, mode: "blind",
          guideline_version: "ag-1", rationale: null, comment: null, supersedes_id: null,
          submitted: false, created_at: "2026-11-11T10:00:00Z",
        }] }));
        await show(workspaceEl(), locale);
        const input = unit(`${field}|${line}`);
        await fill(input, "   ");
        await click(byText("button", copy.saveDraft));
        expect(labelPosts()).toHaveLength(0);
        expect(host.textContent).not.toContain(copy.draftSaved);
        expect(input.getAttribute("aria-invalid")).toBe("true");
        expect(document.activeElement).toBe(input);
        const error = document.getElementById(input.getAttribute("aria-describedby")!);
        expect(error?.textContent).toBe(locale === "ru"
          ? "Пустое поле не удаляет сохранённую метку. Введите значение или выберите «Нет в документе» / «Неоднозначно»."
          : "Бос өріс сақталған белгіні жоймайды. Мән енгізіңіз немесе «Құжатта жоқ» / «Анық емес» таңдаңыз.");
        const flags = input.parentElement!.querySelectorAll<HTMLButtonElement>('button[aria-pressed]');
        await click(flags[0]);
        expect(input.getAttribute("aria-invalid")).toBe("false");
        await click(byText("button", copy.saveDraft));
        expect(labelPosts()).toHaveLength(1);
        expect(labelPosts()[0].body.labels).toContainEqual(expect.objectContaining({
          field_name: field, line_key: line, flag: "not_present", raw_value: null,
        }));
      });
    }
    it(`${locale}: remembers a successful draft write even when the refreshed form omits it`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      await show(workspaceEl(), locale);
      await fill(unit("contract_number|"), "SAVED-12");
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()).toHaveLength(1);
      await fill(unit("contract_number|"), "");
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()).toHaveLength(1);
      expect(unit("contract_number|").getAttribute("aria-invalid")).toBe("true");
      expect(host.textContent).not.toContain(copy.draftSaved);
      await fill(unit("contract_number|"), "CORRECTED-13");
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()).toHaveLength(2);
      expect(labelPosts()[1].body.labels[0].raw_value).toBe("CORRECTED-13");
    });
    it(`${locale}: locks a persisted BoQ row against removal when the refreshed form omits it`, async () => {
      const copy = annotationCopy(locale);
      formRoute(boqForm());
      await show(workspaceEl(), locale);
      await click(byText("button", copy.addLine));
      const remove = host.querySelector<HTMLButtonElement>(`button[aria-label="${copy.removeLine} p2:r1"]`)!;
      expect(remove.disabled).toBe(false);
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()).toHaveLength(1);
      expect(remove.disabled).toBe(true);
      expect(remove.title).toBe(copy.removeLocked);
      expect(unit("row_kind|p2:r1")).not.toBeNull();
    });
    it(`${locale}: does not treat a refused draft write as persisted`, async () => {
      const copy = annotationCopy(locale);
      formRoute(contractForm());
      const base = router;
      let failed = true;
      router = (c) => failed && c.method === "POST" && c.url.includes("/labels")
        ? { status: 422, body: { status: 422, type: "https://x/problems/invalid-label", title: "Invalid label" } } : base(c);
      await show(workspaceEl(), locale);
      await fill(unit("contract_number|"), "UNSAVED");
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()).toHaveLength(1);
      failed = false;
      await fill(unit("contract_number|"), "");
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()).toHaveLength(2);
      expect(labelPosts()[1].body.labels).toEqual([]);
      expect(host.textContent).toContain(copy.draftSaved);
    });
  }
  it("shows the server's 422 incomplete-submission `missing` list", async () => {
    formRoute(contractForm());
    const base = router;
    router = (c) => c.method === "POST" && c.url.includes("/labels") && c.body.submit
      ? { status: 422, body: { type: "https://x/problems/incomplete-submission", title: "Not every field is labelled", status: 422, missing: ["customer", "completion_deadline"] } }
      : base(c);
    await show(workspaceEl());
    await fillAll();
    await click(byText("button", "Сдать разметку"));
    expect(labelPosts()).toHaveLength(1);
    const items = [...document.querySelectorAll('[data-testid="missing-fields"] li')].map((li) => li.textContent);
    expect(items).toEqual(["Заказчик", "Срок завершения"]);
    expect(document.body.textContent).not.toContain("Разметка сдана");
  });
  it("localizes an unstructured unnormalizable-value error", async () => {
    formRoute(contractForm());
    const base = router;
    router = (c) => c.method === "POST" && c.url.includes("/labels")
      ? { status: 422, body: { type: "https://x/problems/invalid-label", title: "Invalid label", status: 422, detail: "contract_date: value cannot be normalised" } }
      : base(c);
    await show(workspaceEl());
    await fill(unit("contract_date|"), "вчера");
    await click(byText("button", "Сохранить черновик"));
    expect(document.body.textContent).toContain("Значение не удалось нормализовать");
    expect(document.body.textContent).not.toContain("contract_date: value cannot be normalised");
  });
  it("is read-only once submitted", async () => {
    formRoute(contractForm({ submitted: true }));
    await show(workspaceEl());
    expect(document.body.textContent).toContain("уже сдана");
    expect(document.querySelector("fieldset")!.disabled).toBe(true);
    expect([...document.querySelectorAll("button")].some((b) => b.textContent === "Сдать разметку")).toBe(false);
  });
});

describe("submitted annotation evidence navigation", () => {
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract_v1", "boq_v1"] as const) {
      it(`${locale}: keeps ${schema} evidence keyboard-accessible after submission`, async () => {
        const copy = annotationCopy(locale);
        const field = schema === "contract_v1" ? "contract_number" : "item_code";
        const line = schema === "contract_v1" ? "" : "p2:r1";
        const form = schema === "contract_v1" ? contractForm : boqForm;
        formRoute(form({ submitted: true, labels: [{
          id: "l1", document_id: "d1", annotator: "Aida", role: "A", field_name: field, line_key: line,
          flag: "value", raw_value: "12", canonical_value: "12", evidence: { page_no: 2, bbox: [10, 20, 110, 60] }, mode: "blind",
          guideline_version: "ag-1", rationale: null, comment: null, supersedes_id: null,
          submitted: true, created_at: "2026-11-11T10:00:00Z",
        }] }));
        await show(workspaceEl(), locale);
        const links = [...host.querySelectorAll<HTMLButtonElement>("button")].filter((b) => b.title === copy.evidenceGo && !b.matches(":disabled"));
        expect(links).toHaveLength(1);
        expect(links[0].getAttribute("aria-label")).toContain(fieldLabel(copy, field));
        expect(links[0].closest('[role="group"]')?.textContent).toContain(fieldLabel(copy, field));
        if (line) expect(links[0].closest('[role="group"]')?.textContent).toContain(line);
        await act(async () => links[0].focus());
        expect(document.activeElement).toBe(links[0]);
        await click(links[0]);
        expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("2");
        expect(host.querySelector("[data-pdf-bbox]")?.getAttribute("data-pdf-bbox")).toBe("[10,20,110,60]");
        expect(host.querySelector("fieldset")?.disabled).toBe(true);
        expect(labelPosts()).toHaveLength(0);
        expect(host.textContent).not.toContain(copy.saveDraft);
      });
    }
  }
});

describe("authoritative submitted annotation refresh", () => {
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract_v1", "boq_v1"] as const) {
      it(`${locale}: replaces a local ${schema} draft with the submitted server values and sources`, async () => {
        const copy = annotationCopy(locale);
        const form = schema === "contract_v1" ? contractForm : boqForm;
        const field = schema === "contract_v1" ? "contract_number" : "item_code";
        const line = schema === "contract_v1" ? "" : "p2:r1";
        formRoute(form());
        await show(workspaceEl(), locale);
        if (line) await click(byText("button", copy.addLine));
        await fill(unit(`${field}|${line}`), "UNSAVED-LOCAL");
        await act(async () => unit(`${field}|${line}`).focus());
        await click(document.getElementById("mock-pick"));
        const comment = document.querySelector<HTMLTextAreaElement>(line ? `textarea[name="comment-${line}"]` : `textarea[name="comment-${field}"]`)!;
        await fill(comment, "UNSAVED-COMMENT");
        // Another tab submits the same assignment before this tab refreshes.
        formRoute(form({ submitted: true, labels: [{
          id: "submitted-label", document_id: "d1", annotator: "Aida", role: "A", field_name: field, line_key: line,
          flag: "value", raw_value: "SAVED-SERVER", canonical_value: "saved-server", evidence: { page_no: 2 }, mode: "blind",
          guideline_version: "ag-1", rationale: null, comment: "SAVED-COMMENT", supersedes_id: null,
          submitted: true, created_at: "2026-11-11T10:00:00Z",
        }] }));
        await act(async () => { await client.refetchQueries({ queryKey: ["annotation-form"] }); });
        await flush();
        expect(unit(`${field}|${line}`).value).toBe("SAVED-SERVER");
        expect(host.querySelector<HTMLTextAreaElement>(line ? `textarea[name="comment-${line}"]` : `textarea[name="comment-${field}"]`)?.value).not.toBe("UNSAVED-COMMENT");
        expect(host.querySelector("fieldset")?.disabled).toBe(true);
        expect(host.textContent).toContain(copy.alreadySubmitted);
        const sources = [...host.querySelectorAll<HTMLButtonElement>("button")].filter((b) => b.title === copy.evidenceGo && !b.matches(":disabled"));
        expect(sources).toHaveLength(1);
        await click(sources[0]);
        expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("2");
        expect(labelPosts()).toHaveLength(0);
        // Append-only corrections to an already submitted snapshot must also appear.
        const next = form({ submitted: true, labels: [{
          id: "corrected-label", document_id: "d1", annotator: "Aida", role: "A", field_name: field, line_key: line,
          flag: "value", raw_value: "CORRECTED-SERVER", canonical_value: "corrected-server", evidence: { page_no: 1 }, mode: "blind",
          guideline_version: "ag-1", rationale: null, comment: null, supersedes_id: "submitted-label",
          submitted: true, created_at: "2026-11-11T11:00:00Z",
        }] });
        formRoute(next);
        await act(async () => { await client.refetchQueries({ queryKey: ["annotation-form"] }); });
        await flush();
        expect(unit(`${field}|${line}`).value).toBe("CORRECTED-SERVER");
        const correctedSource = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.title === copy.evidenceGo && !b.matches(":disabled"))!;
        await click(correctedSource);
        expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("1");
        expect(labelPosts()).toHaveLength(0);
      });
    }
  }
});

describe("authoritative label-save submission state", () => {
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract_v1", "boq_v1"] as const) {
      for (const failedRead of [false, true]) {
        it(`${locale}: locks ${schema} on a submitted draft response with ${failedRead ? "failed" : "stale"} GET`, async () => {
          const copy = annotationCopy(locale);
          formRoute(schema === "contract_v1" ? contractForm() : boqForm());
          const base = router;
          let written = false;
          router = (call) => {
            if (call.method === "POST" && call.url.includes("/labels")) {
              written = true;
              return { status: 201, body: { saved: [], submitted: true } };
            }
            if (written && failedRead && FORM_URL.test(call.url)) return { status: 503, body: { status: 503, title: "Synthetic read failure" } };
            return base(call);
          };
          await show(workspaceEl(), locale);
          if (schema === "boq_v1") await click(byText("button", copy.addLine));
          const key = schema === "contract_v1" ? "contract_number|" : "item_code|p2:r1";
          await fill(unit(key), "SYNTHETIC-SAVED");
          const save = byText("button", copy.saveDraft);
          await click(save);
          expect(labelPosts()).toHaveLength(1);
          expect(labelPosts()[0].body.submit).toBe(false);
          expect(unit(key).matches(":disabled")).toBe(true);
          expect(host.textContent).toContain(copy.alreadySubmitted);
          expect(host.querySelector(".ann-form")?.textContent).not.toContain(copy.draftSaved);
          expect(host.textContent).not.toContain(copy.submittedOk);
          expect(host.textContent).not.toContain(copy.saveDraft);
          expect(host.querySelector('[data-pdf-picking]')?.getAttribute("data-pdf-picking")).toBe("false");
          if (failedRead) expect(host.textContent).toContain(copy.formRefreshFailed);
          await click(document.getElementById("mock-pick"));
          expect(labelPosts()).toHaveLength(1);
        });
      }
    }
  }
});

describe("comments, per-field errors and verbatim identifiers", () => {
  const invalidLabel = (errors: unknown[]) => ({ status: 422, body: { type: "https://x/problems/invalid-label", title: "Invalid label", status: 422, detail: "contract_date: not a date", errors } });
  it.each((["ru", "kk"] as const).flatMap((locale) => (["contract", "boq"] as const).map((schema) => ({ locale, schema }))))("focuses server-rejected cells after pending controls unlock ($schema, $locale)", async ({ locale, schema }) => {
    const copy = annotationCopy(locale);
    formRoute(schema === "contract" ? contractForm() : boqForm());
    const base = router;
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const nativeFetch = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") await gate;
      return nativeFetch(input, init);
    });
    const field = schema === "contract" ? "contract_date" : "quantity";
    const later = schema === "contract" ? "total_amount" : "line_total";
    const line = schema === "contract" ? "" : "p2:r1";
    // Response order need not be reading order.
    router = (c) => c.method === "POST" && c.url.includes("/labels")
      ? invalidLabel([
        { field_name: later, line_key: line, code: "invalid-amount", message: "bad" },
        { field_name: field, line_key: line, code: schema === "contract" ? "invalid-date" : "invalid-amount", message: "bad" },
      ]) : base(c);
    await show(workspaceEl(), locale);
    if (schema === "boq") await click(byText("button", copy.addLine));
    await fill(unit(`${field}|${line}`), "SYNTHETIC-INVALID");
    await fill(unit(`${later}|${line}`), "SYNTHETIC-INVALID-2");
    const save = byText("button", copy.saveDraft);
    await act(async () => save.focus());
    await click(save);
    expect(unit(`${field}|${line}`).matches(":disabled")).toBe(true);
    expect(document.activeElement).not.toBe(unit(`${field}|${line}`));
    await act(async () => release()); await flush();
    const target = unit(`${field}|${line}`);
    expect(target.matches(":disabled")).toBe(false);
    expect(document.activeElement).toBe(target);
    expect(target.value).toBe("SYNTHETIC-INVALID");
    expect(target.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(target.getAttribute("aria-describedby")!)).not.toBeNull();
    expect(labelPosts()).toHaveLength(1);
    // Editing another cell must not repeatedly steal focus back to the error.
    const other = unit(`${later}|${line}`);
    await act(async () => other.focus());
    await fill(other, "100");
    expect(document.activeElement).toBe(other);
  });
  it.each(["ru", "kk"] as const)("focuses a server-reported submission gap after controls unlock (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    formRoute(contractForm());
    const base = router;
    router = (c) => c.method === "POST" && c.url.includes("/labels")
      ? { status: 422, body: { type: "https://x/problems/incomplete-submission", status: 422, title: "Incomplete", missing: ["completion_deadline", "customer"] } }
      : base(c);
    await show(workspaceEl(), locale);
    for (const field of CONTRACT) await fill(unit(`${field}|`), "SYNTHETIC");
    const submit = byText("button", copy.submit);
    await act(async () => submit.focus());
    await click(submit);
    expect(labelPosts()).toHaveLength(1);
    expect(document.activeElement).toBe(unit("customer|"));
    expect(unit("customer|").matches(":disabled")).toBe(false);
    expect(unit("customer|").value).toBe("SYNTHETIC");
    expect(host.textContent).not.toContain(copy.submittedOk);
  });
  it("renders the guideline version verbatim with an ASCII hyphen (never an en dash)", async () => {
    formRoute(contractForm());
    await show(workspaceEl());
    const ident = document.querySelector("code.ident")!;
    expect(ident.textContent).toBe("ag-1");
    expect(ident.textContent).not.toMatch(/[\u2010-\u2015\u2212]/);
    expect(ident.getAttribute("translate")).toBe("no");
  });
  it("sends a per-field comment and restores saved comments", async () => {
    formRoute(contractForm());
    await show(workspaceEl());
    await fill(unit("contract_number|"), "12-А");
    await fill(document.querySelector('textarea[name="comment-contract_number"]')!, "  две редакции  ");
    await click(byText("button", "Сохранить черновик"));
    expect(labelPosts()[0].body.labels[0]).toMatchObject({ field_name: "contract_number", comment: "две редакции" });
    await act(async () => root.unmount());
    client.clear();
    root = createRoot(host);
    const saved = { id: "l1", document_id: "d1", annotator: "Aida", role: "A" as const, field_name: "contract_number", line_key: "", flag: "value" as const, raw_value: "12", canonical_value: "12", evidence: null, mode: "blind" as const, guideline_version: "ag-1", rationale: null, comment: "из сохранённого", supersedes_id: null, submitted: false, created_at: "2026-11-11T10:00:00Z" };
    formRoute(contractForm({ labels: [saved] }));
    await show(workspaceEl());
    expect((document.querySelector('textarea[name="comment-contract_number"]') as HTMLTextAreaElement).value).toBe("из сохранённого");
  });
  it("BoQ: one comment per line is stored on the row_kind label of that line", async () => {
    formRoute(boqForm());
    await show(workspaceEl());
    await click(byText("button", "Добавить строку"));
    await fill(document.querySelector('textarea[name="comment-p2:r1"]')!, "строка нечитаема");
    await click(byText("button", "Сохранить черновик"));
    const labels = labelPosts()[0].body.labels;
    expect(labels).toEqual([expect.objectContaining({ field_name: "row_kind", line_key: "p2:r1", comment: "строка нечитаема" })]);
  });
  it("marks the offending fields with localized messages (RU) and clears one on edit", async () => {
    formRoute(contractForm());
    const base = router;
    router = (c) => c.method === "POST" && c.url.includes("/labels")
      ? invalidLabel([
          { field_name: "contract_date", line_key: "", code: "invalid-date", message: "not a date" },
          { field_name: "total_amount", line_key: "", code: "invalid-amount", message: "not a number" },
        ])
      : base(c);
    await show(workspaceEl());
    await fill(unit("contract_date|"), "вчера");
    await fill(unit("total_amount|"), "много");
    await click(byText("button", "Сохранить черновик"));
    const date = document.getElementById("ann-err-contract_date")!;
    expect(date.textContent).toContain("Это не дата");
    expect(date.getAttribute("data-error-code")).toBe("invalid-date");
    expect(document.getElementById("ann-err-total_amount")!.textContent).toContain("Это не число");
    expect(unit("contract_date|").getAttribute("aria-invalid")).toBe("true");
    expect(unit("contract_date|").getAttribute("aria-describedby")).toBe("ann-err-contract_date");
    expect(document.body.textContent).toContain("Исправьте отмеченные поля.");
    expect(document.body.textContent).not.toContain("Ничего не сохранено");
    expect(document.body.textContent).not.toContain("Значение не удалось нормализовать");
    await fill(unit("contract_date|"), "15.03.2025");
    expect(document.getElementById("ann-err-contract_date")).toBeNull();
    expect(document.getElementById("ann-err-total_amount")).not.toBeNull();
  });
  it("renders field errors in KK and next to BoQ cells", async () => {
    formRoute(boqForm());
    const base = router;
    router = (c) => c.method === "POST" && c.url.includes("/labels")
      ? invalidLabel([{ field_name: "quantity", line_key: "p2:r1", code: "invalid-amount", message: "x" }])
      : base(c);
    await show(workspaceEl(), "kk");
    await click(byText("button", "Жол қосу"));
    await fill(unit("quantity|p2:r1"), "abc");
    await click(byText("button", "Жобаны сақтау"));
    const error = document.getElementById("ann-err-quantity|p2:r1");
    expect(error?.textContent).toContain("Бұл сан емес");
  });
  it("shows A/B comments in disputes", async () => {
    const lab = (role: "A" | "B", comment: string | null) => ({ id: role, document_id: "d1", annotator: role, role, field_name: "customer", line_key: "", flag: "value" as const, raw_value: "x", canonical_value: "x", evidence: null, mode: "blind" as const, guideline_version: "ag-1", rationale: null, comment, supersedes_id: null, submitted: true, created_at: "2026-11-11T10:00:00Z" });
    const dispute: Dispute = { unit: { document_id: "d1", field_name: "customer", line_key: "" }, a: lab("A", null), b: lab("B", "печать нечёткая") };
    await show(createElement(DisputeCard, { taskId: "t1", dispute, filename: "c.pdf", adjudicator: "Arbiter" }));
    const sides = document.querySelectorAll(".ann-side");
    expect(sides[0].textContent).not.toContain("Комментарий");
    expect(sides[1].textContent).toContain("печать нечёткая");
  });
});

describe("keyboard and evidence", () => {
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract", "boq"] as const) {
      it.each(["flag", "comment"] as const)(`${locale}/${schema}: PDF evidence follows the %s control's field`, async (control) => {
        const copy = annotationCopy(locale);
        formRoute(schema === "contract" ? contractForm() : boqForm());
        await show(workspaceEl(), locale);
        if (schema === "boq") await click(byText("button", copy.addLine));
        const previous = schema === "contract" ? "contract_number|" : "item_code|p2:r1";
        const selected = schema === "contract" ? "customer|" : control === "comment" ? "row_kind|p2:r1" : "quantity|p2:r1";
        await fill(unit(previous), "KEEP-OLD");
        await act(async () => unit(previous).focus());
        await click(document.querySelector("#mock-pick-two"));
        if (control === "flag") {
          const field = unit(selected).closest(schema === "contract" ? ".ann-field" : "td")!;
          const button = field.querySelector<HTMLButtonElement>("button[aria-pressed]")!;
          await act(async () => button.focus());
          await click(button);
        } else {
          if (schema === "contract") await fill(unit(selected), "NEW-CUSTOMER");
          const name = schema === "contract" ? "comment-customer" : "comment-p2:r1";
          const comment = document.querySelector<HTMLTextAreaElement>(`[name="${name}"]`)!;
          await act(async () => comment.focus());
          await fill(comment, "Selected unit comment");
        }
        await click(document.querySelector("#mock-pick"));
        await click(byText("button", copy.saveDraft));
        const labels = labelPosts()[0].body.labels as { field_name: string; line_key: string; evidence: unknown }[];
        const get = (key: string) => labels.find((label) => `${label.field_name}|${label.line_key}` === key)!;
        expect(get(previous).evidence).toEqual({ page_no: 2, bbox: [5, 6, 50, 60] });
        expect(get(selected).evidence).toEqual({ page_no: 3, bbox: [10, 20, 110, 60] });
      });
    }
  }
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract", "boq"] as const) {
      it(`${locale}/${schema}: Shift+Enter moves up without submitting the annotation`, async () => {
        const copy = annotationCopy(locale);
        formRoute(schema === "contract" ? contractForm() : boqForm());
        await show(workspaceEl(), locale);
        if (schema === "boq") {
          await click(byText("button", copy.addLine));
          await click(byText("button", copy.addLine));
        }
        const previous = unit(schema === "contract" ? "contract_number|" : "quantity|p2:r1");
        const current = unit(schema === "contract" ? "contract_date|" : "quantity|p2:r2");
        await act(async () => current.focus());
        const event = new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true });
        await act(async () => { current.dispatchEvent(event); });
        expect(event.defaultPrevented).toBe(true);
        expect(document.activeElement).toBe(previous);
        const first = new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true });
        await act(async () => { previous.dispatchEvent(first); });
        expect(first.defaultPrevented).toBe(true);
        expect(document.activeElement).toBe(previous);
        expect(labelPosts()).toHaveLength(0);
      });
    }
  }
  it("Enter moves to the next field, Alt+0 / Alt+/ toggle flags", async () => {
    formRoute(contractForm());
    await show(workspaceEl());
    const first = unit("contract_number|");
    first.focus();
    await act(async () => { first.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
    expect(document.activeElement).toBe(unit("contract_date|"));
    const date = unit("contract_date|");
    await act(async () => { date.dispatchEvent(new KeyboardEvent("keydown", { key: "0", code: "Digit0", altKey: true, bubbles: true, cancelable: true })); });
    expect(unit("contract_date|").value).toBe("нет в документе");
    expect(unit("contract_date|").readOnly).toBe(true);
    await act(async () => { unit("contract_date|").dispatchEvent(new KeyboardEvent("keydown", { key: "/", code: "Slash", altKey: true, bubbles: true, cancelable: true })); });
    expect(unit("contract_date|").value).toBe("неоднозначно");
    await act(async () => { unit("contract_date|").dispatchEvent(new KeyboardEvent("keydown", { key: "/", code: "Slash", altKey: true, bubbles: true, cancelable: true })); });
    expect(unit("contract_date|").readOnly).toBe(false);
  });
  it("attaches the clicked PDF page and bbox to the focused field and sends it as evidence", async () => {
    formRoute(contractForm());
    await show(workspaceEl());
    await click(document.querySelector("#mock-pick"));
    expect(document.body.textContent).toContain("Сначала выберите поле");
    unit("customer|").focus();
    await fill(unit("customer|"), "ТОО «А»");
    await click(document.querySelector("#mock-pick"));
    expect(document.body.textContent).toContain("стр. 3 · область");
    await click(byText("button", "Сохранить черновик"));
    expect(labelPosts()[0].body.labels[0].evidence).toEqual({ page_no: 3, bbox: [10, 20, 110, 60] });
  });
  it("BoQ grid: add a line, Enter goes down a row, saved lines cannot be removed, gaps use per-line keys", async () => {
    const saved = { id: "l1", document_id: "d1", annotator: "Aida", role: "A" as const, field_name: "item_code", line_key: "p2:r1", flag: "value" as const, raw_value: "1.1", canonical_value: "1.1", evidence: null, mode: "blind" as const, guideline_version: "ag-1", rationale: null, comment: null, supersedes_id: null, submitted: false, created_at: "2026-11-11T10:00:00Z" };
    formRoute(boqForm({ labels: [saved] }));
    await show(workspaceEl());
    expect(document.querySelectorAll("tbody tr:not(.ann-comment-row)")).toHaveLength(1);
    expect((document.querySelector('[aria-label="Удалить строку p2:r1"]') as HTMLButtonElement).disabled).toBe(true);
    await click(byText("button", "Добавить строку"));
    expect(document.querySelectorAll("tbody tr:not(.ann-comment-row)")).toHaveLength(2);
    expect(unit("row_kind|p2:r2").value).toBe("item");
    expect(document.activeElement).toBe(unit("item_code|p2:r2"));
    unit("item_code|p2:r1").focus();
    await act(async () => { unit("item_code|p2:r1").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
    expect(document.activeElement).toBe(unit("item_code|p2:r2"));
    await click(byText("button", "Сдать разметку"));
    expect(labelPosts()).toHaveLength(0);
    const items = [...document.querySelectorAll('[data-testid="missing-fields"] li')].map((li) => li.textContent);
    expect(items).toContain("Ед. изм. · p2:r1");
    expect(items).toContain("Сумма по строке · p2:r2");
    await click(document.querySelector('[aria-label="Удалить строку p2:r2"]'));
    expect(document.querySelectorAll("tbody tr:not(.ann-comment-row)")).toHaveLength(1);
  });
});

describe("BoQ sampled-page navigation", () => {
  for (const locale of ["ru", "kk"] as const) for (const submitted of [false, true]) {
    it(`${locale}: opens the sample and keeps page shortcuts accessible when submitted=${submitted}`, async () => {
      formRoute(boqForm({ sampled_pages: [2, 4], submitted }));
      await show(workspaceEl(), locale);
      const copy = annotationCopy(locale);
      expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("2");
      const group = host.querySelector<HTMLElement>(`[role="group"][aria-label="${copy.sampledPages}"]`)!;
      expect(group).not.toBeNull();
      const buttons = [...group.querySelectorAll<HTMLButtonElement>("button")];
      expect(buttons.map((button) => button.textContent?.trim())).toEqual([`${copy.evidencePage} 2`, `${copy.evidencePage} 4`]);
      expect(buttons.every((button) => !button.matches(":disabled") && button.tabIndex === 0)).toBe(true);
      await act(async () => buttons[1].focus());
      expect(document.activeElement).toBe(buttons[1]);
      await click(buttons[1]);
      expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("4");
      await click(buttons[0]);
      expect(host.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("2");
      expect(labelPosts()).toHaveLength(0);
    });
  }
});

describe("BoQ rapid row creation", () => {
  it.each(["ru", "kk"] as const)("focuses each new BoQ row before attaching evidence (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    formRoute(boqForm());
    await show(workspaceEl(), locale);
    const add = byText("button", copy.addLine);
    await act(async () => add.focus());
    await click(add);
    expect(document.activeElement).toBe(unit("item_code|p2:r1"));
    await fill(unit("item_code|p2:r1"), "SYNTHETIC-FIRST");
    await act(async () => add.focus());
    await click(add);
    const second = unit("item_code|p2:r2");
    expect(document.activeElement).toBe(second);
    await fill(second, "SYNTHETIC-SECOND");
    await click(document.getElementById("mock-pick-two"));
    await click(byText("button", copy.saveDraft));
    const labels = labelPosts()[0].body.labels;
    expect(labels.find((label: { field_name: string; line_key: string }) => label.field_name === "item_code" && label.line_key === "p2:r2").evidence).toEqual({ page_no: 2, bbox: [5, 6, 50, 60] });
    expect(labels.find((label: { field_name: string; line_key: string }) => label.field_name === "item_code" && label.line_key === "p2:r1").evidence).toBeNull();
  });
  it.each(["ru", "kk"] as const)("allocates row keys independently per sample page (%s)", async (locale) => {
    formRoute(boqForm());
    const copy = annotationCopy(locale);
    await show(workspaceEl(), locale);
    const add = byText("button", copy.addLine);
    await act(async () => { add.click(); add.click(); });
    await fill(host.querySelector('[name="new-line-page"]')!, "4");
    await act(async () => { add.click(); add.click(); });
    expect([...host.querySelectorAll(".ann-grid-table tbody th code")].map((node) => node.textContent)).toEqual(["p2:r1", "p2:r2", "p4:r1", "p4:r2"]);
    await fill(unit("description|p2:r2"), "SYNTHETIC PAGE TWO");
    await fill(unit("description|p4:r2"), "SYNTHETIC PAGE FOUR");
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()[0].body.labels.filter((label: { field_name: string }) => label.field_name === "description")).toEqual([
      expect.objectContaining({ line_key: "p2:r2", raw_value: "SYNTHETIC PAGE TWO" }),
      expect.objectContaining({ line_key: "p4:r2", raw_value: "SYNTHETIC PAGE FOUR" }),
    ]);
  });
  it.each(["ru", "kk"] as const)("keeps rapidly added rows independently editable and saveable (%s)", async (locale) => {
    formRoute(boqForm());
    const copy = annotationCopy(locale);
    await show(workspaceEl(), locale);
    const add = byText("button", copy.addLine);
    await act(async () => { add.click(); add.click(); add.click(); });
    expect([...host.querySelectorAll(".ann-grid-table tbody th code")].map((node) => node.textContent)).toEqual(["p2:r1", "p2:r2", "p2:r3"]);
    for (let n = 1; n <= 3; n++) await fill(unit(`item_code|p2:r${n}`), `SYNTHETIC-${n}`);
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()[0].body.labels.filter((label: { field_name: string }) => label.field_name === "item_code")).toEqual([1, 2, 3].map((n) => expect.objectContaining({ line_key: `p2:r${n}`, raw_value: `SYNTHETIC-${n}` })));
    // Successful writes remain persisted even when the mocked refresh is stale.
    expect(host.querySelector<HTMLButtonElement>(`[aria-label="${copy.removeLine} p2:r3"]`)!.disabled).toBe(true);
    await click(add);
    await click(document.querySelector(`[aria-label="${copy.removeLine} p2:r4"]`));
    await act(async () => { add.click(); add.click(); });
    expect([...host.querySelectorAll(".ann-grid-table tbody th code")].map((node) => node.textContent)).toEqual(["p2:r1", "p2:r2", "p2:r3", "p2:r4", "p2:r5"]);
    expect(unit("item_code|p2:r1").value).toBe("SYNTHETIC-1");
    expect(unit("item_code|p2:r3").value).toBe("SYNTHETIC-3");
    expect(unit("item_code|p2:r4").value).toBe("");
  });
});

describe("BoQ row deletion ownership", () => {
  it.each(["ru", "kk"] as const)("drops the removed row's active evidence target and focuses add-line (%s)", async (locale) => {
    formRoute(boqForm());
    const copy = annotationCopy(locale);
    await show(workspaceEl(), locale);
    await click(byText("button", copy.addLine));
    await fill(unit("item_code|p2:r1"), "REMOVED");
    await click(document.querySelector("#mock-pick-two"));
    await fill(document.querySelector('[name="evidence-text"]')!, "REMOVED SPAN");
    await click(document.querySelector(`[aria-label="${copy.removeLine} p2:r1"]`));
    expect(document.querySelector('.ann-evidence')).toBeNull();
    expect(document.activeElement).toBe(byText("button", copy.addLine));
    await click(document.querySelector("#mock-pick"));
    expect(document.body.textContent).toContain(copy.pickNeedsField);
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()[0].body.labels).toEqual([]);
    await click(byText("button", copy.addLine));
    expect(unit("item_code|p2:r1").value).toBe("");
    expect(document.querySelector('[name="evidence-text"]')!.matches(":disabled")).toBe(true);
  });
  it.each(["ru", "kk"] as const)("preserves another row's active evidence when removing an inactive row (%s)", async (locale) => {
    formRoute(boqForm());
    const copy = annotationCopy(locale);
    await show(workspaceEl(), locale);
    await click(byText("button", copy.addLine));
    await click(byText("button", copy.addLine));
    await act(async () => unit("item_code|p2:r1").focus());
    await fill(unit("item_code|p2:r1"), "KEPT");
    await click(document.querySelector("#mock-pick-two"));
    await click(document.querySelector(`[aria-label="${copy.removeLine} p2:r2"]`));
    expect(document.querySelector('.ann-evidence')?.textContent).toContain("p2:r1");
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()[0].body.labels).toEqual([
      expect.objectContaining({ field_name: "row_kind", line_key: "p2:r1" }),
      expect.objectContaining({ field_name: "item_code", line_key: "p2:r1", raw_value: "KEPT", evidence: { page_no: 2, bbox: [5, 6, 50, 60] } }),
    ]);
  });
});

describe("workspace evidence and save ownership", () => {
  it.each(["ru", "kk"] as const)("drops old box and text when attaching another page in %s", async (locale) => {
    formRoute(contractForm());
    const copy = annotationCopy(locale);
    await show(workspaceEl(), locale);
    await act(async () => unit("customer|").focus());
    await fill(unit("customer|"), "SYNTHETIC PARTY");
    await click(document.querySelector("#mock-pick"));
    await fill(document.querySelector('[name="evidence-text"]')!, "PAGE THREE SPAN");
    await click(document.querySelector("#mock-page-two"));
    await click([...document.querySelectorAll("button")].find((b) => b.textContent?.startsWith(copy.evidenceAttachPage)));
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()[0].body.labels[0].evidence).toEqual({ page_no: 2 });
  });
  it.each(["ru", "kk"] as const)("uses the clicked page, not a lagging viewer callback in %s", async (locale) => {
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    await act(async () => unit("customer|").focus());
    await fill(unit("customer|"), "SYNTHETIC PARTY");
    await click(document.querySelector("#mock-pick-two"));
    await click(byText("button", annotationCopy(locale).saveDraft));
    expect(labelPosts()[0].body.labels[0].evidence).toEqual({ page_no: 2, bbox: [5, 6, 50, 60] });
  });
  it.each((["ru", "kk"] as const).flatMap((locale) =>
    [false, true].flatMap((first) => [false, true].map((second) => ({ locale, first, second }))),
  ))("serializes rapid label saves (first=$first, second=$second, $locale)", async ({ locale, first, second }) => {
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    const copy = annotationCopy(locale);
    for (const name of CONTRACT) await fill(unit(`${name}|`), "SYNTHETIC");
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const send = vi.spyOn(annotationApi, "saveLabels").mockImplementation(async (_task, _doc, input) => {
      await gate;
      return { saved: [], submitted: input.submit };
    });
    const draft = byText("button", copy.saveDraft);
    const form = host.querySelector(".ann-form form")!;
    const activate = (final: boolean) => final
      ? form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }))
      : draft.click();
    try {
      // Both activations precede React Query's pending render.
      await act(async () => { activate(first); activate(second); });
      await flush();
      expect(send).toHaveBeenCalledTimes(1);
      expect(send.mock.calls[0][2].submit).toBe(first);
      expect(send.mock.calls[0][2].labels).toHaveLength(CONTRACT.length);
    } finally {
      await act(async () => { release(); await gate; });
      await flush();
    }
    if (first) {
      expect(host.textContent).toContain(copy.alreadySubmitted);
      await act(async () => form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
      expect(send).toHaveBeenCalledTimes(1);
    } else {
      await click(byText("button", copy.saveDraft));
      expect(send).toHaveBeenCalledTimes(2);
    }
  });
  it.each(["ru", "kk"] as const)("releases the label save guard after failure (%s)", async (locale) => {
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    const copy = annotationCopy(locale);
    await fill(unit("customer|"), "SYNTHETIC PARTY");
    const send = vi.spyOn(annotationApi, "saveLabels")
      .mockRejectedValueOnce(new ApiError(503, { status: 503, title: "Unavailable" }))
      .mockResolvedValue({ saved: [], submitted: false });
    await click(byText("button", copy.saveDraft));
    expect(unit("customer|").value).toBe("SYNTHETIC PARTY");
    await click(byText("button", copy.saveDraft));
    expect(send).toHaveBeenCalledTimes(2);
    expect(host.textContent).toContain(copy.draftSaved);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [false, true].map((final) => ({ locale, final }))))("locks inputs and PDF edits during pending save (final=$final, $locale)", async ({ locale, final }) => {
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    const copy = annotationCopy(locale);
    for (const name of CONTRACT) await fill(unit(`${name}|`), "SYNTHETIC");
    await act(async () => unit("customer|").focus());
    await click(document.querySelector("#mock-pick"));
    const originalFetch = globalThis.fetch;
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") await gate;
      return originalFetch(input, init);
    });
    await click(byText("button", final ? copy.submit : copy.saveDraft));
    try {
      expect(unit("customer|").matches(":disabled")).toBe(true);
      expect(document.querySelector('[data-pdf-picking]')?.getAttribute('data-pdf-picking')).toBe("false");
      expect(document.querySelector('[name="comment-customer"]')!.matches(":disabled")).toBe(true);
      expect(document.querySelector('[name="evidence-text"]')!.matches(":disabled")).toBe(true);
      await click(document.querySelector("#mock-pick-two"));
    } finally {
      await act(async () => { release(); await gate; });
      await flush();
    }
    expect(labelPosts()).toHaveLength(1);
    expect(labelPosts()[0].body.labels.find((l: {field_name: string}) => l.field_name === "customer").evidence.page_no).toBe(3);
    if (!final) {
      expect(unit("customer|").matches(":disabled")).toBe(false);
      expect(document.querySelector('[data-pdf-picking]')?.getAttribute('data-pdf-picking')).toBe("true");
      await click(byText("button", copy.saveDraft));
      expect(labelPosts()[1].body.labels.find((l: {field_name: string}) => l.field_name === "customer").evidence.page_no).toBe(3);
    }
  });
});

describe("adjudication", () => {
  const lab = (role: "A" | "B", raw: string) => ({ id: role, document_id: "d1", annotator: role === "A" ? "Aida" : "Bek", role, field_name: "customer", line_key: "", flag: "value" as const, raw_value: raw, canonical_value: raw.toLowerCase(), evidence: { page_no: 2 }, mode: "blind" as const, guideline_version: "ag-1", rationale: null, comment: null as string | null, supersedes_id: null, submitted: true, created_at: "2026-11-11T10:00:00Z" });
  const dispute: Dispute = { unit: { document_id: "d1", field_name: "customer", line_key: "" }, a: lab("A", "ТОО А"), b: lab("B", "ТОО Б") };
  const card = (adjudicator = "Arbiter") => createElement(DisputeCard, { taskId: "t1", dispute, filename: "contract_ru.pdf", adjudicator });
  const task: TaskDetail = { id: "t1", name: "First", project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open", boq_sample_pages: 2, created_at: "2026-11-11T10:00:00Z", progress: { docs: 1, labelled_by_A: 1, labelled_by_B: 1, disputed: 1, resolved: 0 }, documents: [] };
  it.each((["ru", "kk"] as const).flatMap((locale) => ["committed", "read-failed", "not-committed"].map((outcome) => ({ locale, outcome }))))("refreshes possible adjudication publication after response loss ($locale, $outcome)", async ({ locale, outcome }) => {
    const copy = annotationCopy(locale);
    let attempted = false;
    router = (c) => c.url.endsWith("/disputes") ? {
      status: attempted && outcome === "read-failed" ? 503 : 200,
      body: attempted && outcome === "read-failed" ? { status: 503, title: "Synthetic unavailable" }
        : attempted && outcome === "committed" ? [] : [dispute],
    } : undefined;
    client.setQueryData(["annotation-task", "t1"], task);
    client.setQueryData(["annotation-agreement", "t1"], { synthetic: true });
    client.setQueryData(["annotation-agreement", "other-task"], { synthetic: true });
    client.setQueryData(["annotation-scores", "t1"], [{ synthetic: true }]);
    const send = vi.spyOn(annotationApi, "adjudicate").mockImplementationOnce(async () => {
      attempted = true;
      throw new TypeError("Synthetic response lost after possible commit");
    });
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(host.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeB));
    const raw = host.querySelector<HTMLInputElement>('input[name="raw"]')!;
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Synthetic uncertain rationale");
    await click(byText("button", copy.adjudicate));
    expect(client.getQueryState(["annotation-agreement", "t1"])?.isInvalidated).toBe(true);
    expect(client.getQueryState(["annotation-task", "t1"])?.isInvalidated).toBe(true);
    expect(client.getQueryState(["annotation-agreement", "other-task"])?.isInvalidated).toBe(false);
    expect(client.getQueryState(["annotation-scores", "t1"])?.isInvalidated).toBe(false);
    expect(calls.filter((c) => c.url.endsWith("/disputes"))).toHaveLength(2);
    expect(host.querySelector('input[name="raw"]')).toBe(raw);
    expect(raw.value).toBe(dispute.b!.raw_value);
    expect(host.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(rationale.value).toBe("Synthetic uncertain rationale");
    expect(host.querySelector('[data-adjudication-uncertain]')?.textContent).toBe(copy.adjudicationOutcomeUnknown);
    expect(host.textContent).not.toContain(copy.adjudicationSaved);
    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(outcome !== "not-committed");
    expect(send).toHaveBeenCalledTimes(1); // GET recovery must never replay a decision.
    // Editing/resetting the generic mutation error cannot confirm a commit.
    if (outcome !== "committed") {
      await fill(rationale, "Retained revised rationale");
      expect(host.querySelector('[data-adjudication-uncertain]')).not.toBeNull();
    }
    if (outcome === "not-committed") {
      send.mockResolvedValueOnce(dispute.a!);
      await click(byText("button", copy.adjudicate));
      expect(send).toHaveBeenCalledTimes(2);
      expect(host.querySelector('[data-adjudication-uncertain]')).toBeNull();
      expect(host.textContent).toContain(copy.adjudicationSaved);
      const clean = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(clean);
      expect(clean.defaultPrevented).toBe(false);
    }
  });

  it.each((["ru", "kk"] as const).flatMap((locale) => [408, 503, "decode"].map((failure) => ({ locale, failure }))))("treats ambiguous adjudication responses as possible writes ($locale, $failure)", async ({ locale, failure }) => {
    router = (c) => c.url.endsWith("/disputes") ? { body: [dispute] } : undefined;
    const error = failure === "decode" ? new SyntaxError("Synthetic truncated JSON")
      : new ApiError(Number(failure), { status: Number(failure), title: "Synthetic unavailable" });
    vi.spyOn(annotationApi, "adjudicate").mockRejectedValue(error);
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(host.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeA));
    await fill(host.querySelector('textarea[name="rationale"]')!, "Synthetic rationale");
    await click(byText("button", copy.adjudicate));
    expect(host.querySelector('[data-adjudication-uncertain]')?.textContent).toBe(copy.adjudicationOutcomeUnknown);
    expect(calls.filter((c) => c.url.endsWith("/disputes"))).toHaveLength(2);
  });

  it.each(["ru", "kk"] as const)("keeps a definite adjudication refusal distinct from a possible commit (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    router = (c) => c.url.endsWith("/disputes") ? { body: [dispute] } : undefined;
    client.setQueryData(["annotation-agreement", "t1"], { synthetic: true });
    vi.spyOn(annotationApi, "adjudicate").mockRejectedValue(new ApiError(422, { status: 422, title: "Synthetic refusal" }));
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(host.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeA));
    await fill(host.querySelector('textarea[name="rationale"]')!, "Synthetic refused rationale");
    await click(byText("button", copy.adjudicate));
    expect(client.getQueryState(["annotation-agreement", "t1"])?.isInvalidated).toBe(false);
    expect(calls.filter((c) => c.url.endsWith("/disputes"))).toHaveLength(1);
    expect(host.querySelector('[data-adjudication-uncertain]')).toBeNull();
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(false);
  });
  it.each(["ru", "kk"] as const)("retains a withdrawn dispute draft until explicit discard (%s)", async (locale) => {
    let rows = [dispute];
    router = (c) => c.url.endsWith("/disputes") ? { body: rows } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(host.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeB));
    const raw = host.querySelector<HTMLInputElement>('input[name="raw"]')!;
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Synthetic reasoning retained after external resolution");
    const unloading = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event); return event.defaultPrevented;
    };
    rows = [];
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", "t1"] }); });
    await flush();
    expect(host.querySelector('input[name="raw"]')).toBe(raw);
    expect(raw.value).toBe(dispute.b!.raw_value);
    expect(host.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(rationale.value).toBe("Synthetic reasoning retained after external resolution");
    expect(unloading()).toBe(true);
    expect(host.querySelector('[data-dispute-withdrawn]')).not.toBeNull();
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    // Even synthetic form submission must not send an obsolete basis.
    await act(async () => host.querySelector(".ann-dispute form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(calls.every((c) => c.method === "GET")).toBe(true);
    const discard = host.querySelector<HTMLElement>('[data-discard-dispute]')!;
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await click(discard);
    expect(confirm).toHaveBeenCalledExactlyOnceWith(copy.discardDisputeConfirm);
    expect(host.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(unloading()).toBe(true);
    confirm.mockReturnValue(true);
    await click(discard);
    expect(host.querySelector(".ann-dispute")).toBeNull();
    expect(unloading()).toBe(false);
    expect(host.textContent).toContain(copy.noDisputes);
    expect(calls.every((c) => c.method === "GET")).toBe(true);
  });
  it.each(["ru", "kk"] as const)("requires a new basis review when a withdrawn draft reappears (%s)", async (locale) => {
    const second: Dispute = { ...dispute, unit: { ...dispute.unit, field_name: "contractor" } };
    let rows = [dispute, second];
    router = (c) => c.url.endsWith("/disputes") ? { body: rows } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    const first = host.querySelector(".ann-dispute")!;
    await fill(first.querySelector('input[name="raw"]')!, "SYNTHETIC retained value");
    const rationale = first.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "SYNTHETIC retained rationale");
    rows = [];
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", "t1"] }); });
    await flush();
    // Clean removed cards do not linger and cannot create a phantom draft.
    expect(host.querySelectorAll(".ann-dispute")).toHaveLength(1);
    expect(host.querySelector(".ann-dispute")).toBe(first);
    rows = [{ ...dispute, a: { ...dispute.a!, id: "A-corrected", raw_value: "SYNTHETIC corrected A" } }];
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", "t1"] }); });
    await flush();
    expect(host.querySelector(".ann-dispute")).toBe(first);
    expect(host.querySelector('[data-dispute-withdrawn]')).toBeNull();
    expect(host.querySelector('[data-dispute-changed]')).not.toBeNull();
    expect(rationale.value).toBe("SYNTHETIC retained rationale");
    expect(first.querySelector<HTMLInputElement>('input[name="raw"]')!.value).toBe("SYNTHETIC retained value");
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    await click(host.querySelector('[data-review-dispute]'));
    expect(rationale.value).toBe("SYNTHETIC retained rationale");
    expect(first.querySelector<HTMLInputElement>('input[name="raw"]')!.value).toBe("");
    expect(calls.every((c) => c.method === "GET")).toBe(true);
  });
  it.each(["ru", "kk"] as const)("protects all adjudication drafts with one departure confirmation (%s)", async (locale) => {
    const second: Dispute = { ...dispute, unit: { ...dispute.unit, field_name: "contractor" } };
    router = (c) => c.url.endsWith("/disputes") ? { body: [dispute, second] }
      : c.url.endsWith("/eval/tasks/t1") ? { body: task } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await click(byText("button", copy.sectionDisputes));
    const unloading = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event); return event.defaultPrevented;
    };
    expect(unloading()).toBe(false);
    const inputs = [...host.querySelectorAll<HTMLInputElement>('input[name="raw"]')];
    await fill(inputs[0], "SYNTHETIC A"); await fill(inputs[1], "SYNTHETIC B");
    expect(unloading()).toBe(true);
    await click(byText("button", copy.sectionDocuments));
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const back = host.querySelector<HTMLAnchorElement>('a[href="/research/annotation"]')!;
    const refused = new MouseEvent("click", { bubbles: true, cancelable: true });
    back.dispatchEvent(refused);
    expect(refused.defaultPrevented).toBe(true);
    expect(confirm).toHaveBeenCalledExactlyOnceWith(copy.leaveUnsaved);
    await fill(inputs[0], ""); expect(unloading()).toBe(true);
    await fill(inputs[1], ""); expect(unloading()).toBe(false);
    expect(calls.every((c) => c.method === "GET")).toBe(true);
  });
  it.each(["ru", "kk"] as const)("keeps rejected adjudication protected and releases acknowledged saves (%s)", async (locale) => {
    let saved = false; let reject = true;
    router = (c) => {
      if (c.url.endsWith("/disputes")) return saved ? { status: 503, body: { status: 503 } } : { body: [dispute] };
      if (c.method === "POST") {
        if (reject) return { status: 503, body: { status: 503 } };
        saved = true; return { status: 201, body: dispute.a };
      }
      return undefined;
    };
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(host.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeA));
    await fill(host.querySelector('textarea[name="rationale"]')!, "Synthetic rationale");
    const unloading = () => {
      const event = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented;
    };
    await click(byText("button", copy.adjudicate)); expect(unloading()).toBe(true);
    reject = false;
    await click(byText("button", copy.adjudicate));
    expect(saved).toBe(true); expect(host.textContent).toContain(copy.adjudicationSaved);
    expect(unloading()).toBe(false);
  });
  it.each(["ru", "kk"] as const)("retains adjudication drafts across activated task tabs (%s)", async (locale) => {
    client.setQueryData(["annotation-task", "t1"], task);
    router = (c) => c.url.endsWith("/disputes") ? { body: [dispute] }
      : c.url.endsWith("/scores") ? { body: [] }
      : c.url.endsWith("/agreement") ? { body: { fields: [] } } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    expect(calls).toEqual([]); // Other panels remain lazy until explicitly visited.
    await click(byText("button", copy.sectionDisputes));
    await fill(document.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeB));
    const rationale = document.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Synthetic reasoning to retain");
    for (const section of [copy.sectionMetrics, copy.sectionDocuments]) {
      await click(byText("button", section));
      expect(document.querySelector('textarea[name="rationale"]')).toBe(rationale);
      expect(rationale.closest<HTMLElement>('[role="tabpanel"]')!.hidden).toBe(true);
      expect([...document.querySelectorAll<HTMLElement>('[role="tabpanel"]')].filter((p) => !p.hidden)).toHaveLength(1);
      await click(byText("button", copy.sectionDisputes));
      expect(rationale.closest<HTMLElement>('[role="tabpanel"]')!.hidden).toBe(false);
      expect(rationale.value).toBe("Synthetic reasoning to retain");
      expect(document.querySelector<HTMLInputElement>('input[name="raw"]')!.value).toBe(dispute.b!.raw_value);
      expect(document.querySelector<HTMLInputElement>('input[name="adjudicator"]')!.value).toBe("Synthetic arbiter");
      expect(document.querySelector(".ann-dispute [role=status]")?.textContent).toContain("2");
    }
    expect(calls.filter((c) => c.url.endsWith("/disputes"))).toHaveLength(1);
    expect(calls.every((c) => c.method === "GET")).toBe(true);
    // A different task must never inherit the previous task's local draft.
    client.setQueryData(["annotation-task", "t2"], { ...task, id: "t2" });
    await show(createElement(AnnotationTaskPage, { taskId: "t2" }), locale);
    expect(document.querySelector('textarea[name="rationale"]')).toBeNull();
    expect(document.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toBe(copy.sectionDocuments);
    await click(byText("button", copy.sectionDisputes));
    expect(document.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!.value).toBe("");
  });
  it.each(["ru", "kk"] as const)("preserves the decision on an unchanged submitted-label refresh (%s)", async (locale) => {
    router = (c) => c.url.endsWith("/disputes") ? { body: [dispute] } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await click(byText("button", copy.takeB));
    const rationale = document.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Synthetic stable draft");
    rationale.focus();
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", "t1"] }); });
    await flush();
    expect(document.querySelector("[data-dispute-changed]")).toBeNull();
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(false);
    expect(document.activeElement).toBe(rationale);
    expect(rationale.value).toBe("Synthetic stable draft");
    expect(document.querySelector<HTMLInputElement>('input[name="raw"]')?.value).toBe(dispute.b!.raw_value);
    expect(document.querySelector(".ann-dispute [role=status]")?.textContent).toContain("2");
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => (["a", "b"] as const).map((side) => ({ locale, side }))))("requires a new decision when submitted $side labels change ($locale)", async ({ locale, side }) => {
    let current = dispute;
    let status = 200;
    router = (c) => c.url.endsWith("/disputes") ? { status, body: status === 200 ? [current] : { status, title: "Unavailable" } } : c.method === "POST" ? { status: 201, body: current.a } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(document.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", side === "a" ? copy.takeA : copy.takeB));
    const raw = document.querySelector<HTMLInputElement>('input[name="raw"]')!;
    const rationale = document.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Keep this reasoning for review");
    rationale.focus();
    const oldRaw = raw.value;
    current = { ...dispute, [side]: { ...dispute[side]!, id: `${side}-corrected`, raw_value: "Corrected synthetic party", canonical_value: "corrected synthetic party", evidence: { page_no: 3 }, supersedes_id: dispute[side]!.id } };
    await click(byText("button", copy.refresh));
    expect(raw.value).toBe(oldRaw);
    expect(rationale.value).toBe("Keep this reasoning for review");
    expect(document.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    expect(document.querySelector("[data-dispute-changed]")?.textContent).toBeTruthy();
    await act(async () => document.querySelector(".ann-dispute form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    // A failed read cannot acknowledge the new pair; a successful read alone
    // also cannot silently approve the stale draft.
    status = 503;
    await click(byText("button", copy.refresh));
    expect(document.querySelector("[data-review-dispute]")?.matches(":disabled")).toBe(true);
    expect(raw.value).toBe(oldRaw);
    status = 200;
    await click(byText("button", copy.refresh));
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    await click(document.querySelector("[data-review-dispute]"));
    expect(document.activeElement).toBe(document.querySelector('select[name="flag"]'));
    expect(document.querySelector("[data-dispute-changed]")).toBeNull();
    expect(raw.value).toBe("");
    expect(rationale.value).toBe("Keep this reasoning for review");
    expect(document.querySelector(".ann-dispute [role=status]")?.textContent).toContain(copy.evidenceNone);
    await click(byText("button", side === "a" ? copy.takeA : copy.takeB));
    await click(byText("button", copy.adjudicate));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ raw_value: "Corrected synthetic party", evidence: { page_no: 3 } });
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [false, true].flatMap((failedRefresh) => [false, true].map((unchangedRefresh) => ({ locale, failedRefresh, unchangedRefresh })))))("fences a rejected adjudication basis through refresh ($locale, failed=$failedRefresh, unchanged=$unchangedRefresh)", async ({ locale, failedRefresh, unchangedRefresh }) => {
    let rejected = false;
    let current = dispute;
    let refreshFails = failedRefresh;
    router = (c) => {
      if (c.url.endsWith("/disputes")) return rejected && refreshFails
        ? { status: 503, body: { status: 503, title: "Unavailable" } } : { body: [current] };
      if (c.method === "POST") {
        if (rejected) return { status: 201, body: current.a };
        rejected = true;
        if (!unchangedRefresh) current = { ...dispute, a: { ...dispute.a!, id: "A-corrected", raw_value: "Synthetic corrected party", evidence: { page_no: 3 } } };
        return { status: 409, body: { status: 409, type: "https://qurylys/problems/adjudication-basis-changed", title: "Stale basis" } };
      }
      return undefined;
    };
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(document.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeA));
    const raw = document.querySelector<HTMLInputElement>('input[name="raw"]')!;
    const rationale = document.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Synthetic retained reasoning");
    await click(byText("button", copy.adjudicate));
    const posts = () => calls.filter((c) => c.method === "POST");
    expect(posts()[0].body.expected_basis).toEqual({ a_id: "A", b_id: "B", adjudication_id: null });
    expect(calls.filter((c) => c.url.endsWith("/disputes"))).toHaveLength(2);
    expect(document.querySelector('[data-problem="adjudication-basis-changed"]')).not.toBeNull();
    expect(document.querySelector('[data-problem="adjudication-basis-changed"]')?.textContent).not.toContain("Stale basis");
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    expect(raw.value).toBe(dispute.a!.raw_value);
    expect(rationale.value).toBe("Synthetic retained reasoning");
    await act(async () => document.querySelector(".ann-dispute form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(posts()).toHaveLength(1);
    if (failedRefresh) {
      expect(document.querySelector("[data-review-dispute]")?.matches(":disabled")).toBe(true);
      refreshFails = false;
      await click(byText("button", copy.refresh));
    }
    await click(document.querySelector("[data-review-dispute]"));
    expect(raw.value).toBe("");
    expect(rationale.value).toBe("Synthetic retained reasoning");
    expect(document.activeElement).toBe(document.querySelector('select[name="flag"]'));
    await click(byText("button", copy.takeA));
    await click(byText("button", copy.adjudicate));
    expect(posts()).toHaveLength(2);
    expect(posts()[1].body).toMatchObject({ expected_basis: { a_id: current.a!.id, b_id: "B", adjudication_id: null }, raw_value: current.a!.raw_value, evidence: current.a!.evidence });
  });
  it.each(["ru", "kk"] as const)("keeps PDF page submission independent from a ready adjudication (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    router = (c) => c.url.endsWith("/documents/d1") ? { body: { id: "d1", filename_original: "synthetic.pdf" } } : c.method === "POST" ? { status: 201, body: dispute.a } : undefined;
    await show(card(), locale);
    await click(byText("button", copy.takeA));
    await fill(document.querySelector('textarea[name="rationale"]')!, "Synthetic source checked");
    await click(document.querySelector(".ann-side button"));
    const navigation = document.querySelector<HTMLFormElement>("[data-pdf-navigation]")!;
    // The real PdfViewer submits its own page-number form on Enter/Go.
    await act(async () => navigation.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    await flush();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    expect(document.querySelector("form form")).toBeNull();
    expect((document.querySelector('input[name="raw"]') as HTMLInputElement).value).toBe("ТОО А");
    expect((document.querySelector('textarea[name="rationale"]') as HTMLTextAreaElement).value).toBe("Synthetic source checked");
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(false);
    await click(byText("button", copy.adjudicate));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [401, 403, 404].map((status) => ({ locale, status }))))("revokes dispute PDF after metadata refusal and only restores after success ($status, $locale)", async ({ locale, status: denied }) => {
    let status = 200;
    router = (c) => c.url.endsWith("/documents/d1") ? { status, body: status === 200 ? { id: "d1", filename_original: "synthetic.pdf" } : { status, title: "Unavailable" } } : undefined;
    await show(card(), locale);
    await click(document.querySelector(".ann-side button"));
    expect(document.querySelector("[data-pdf-page]")).not.toBeNull();
    status = denied;
    await act(async () => { await client.invalidateQueries({ queryKey: ["document", "d1"] }); });
    await flush();
    expect(document.querySelector("[data-pdf-page]")).toBeNull();
    status = 503;
    await act(async () => { await client.invalidateQueries({ queryKey: ["document", "d1"] }); });
    await flush();
    expect(document.querySelector("[data-pdf-page]")).toBeNull();
    status = 200;
    await act(async () => { await client.invalidateQueries({ queryKey: ["document", "d1"] }); });
    await flush();
    expect(document.querySelector("[data-pdf-page]")).not.toBeNull();
    expect(calls.every((c) => c.method === "GET" && c.url === "/api/v1/documents/d1")).toBe(true);
  });
  it.each(["ru", "kk"] as const)("retries a failed original metadata read without losing adjudication (%s)", async (locale) => {
    let status = 503;
    router = (c) => c.url.endsWith("/documents/d1") ? { status, body: status === 200 ? { id: "d1", filename_original: "synthetic.pdf" } : { status, title: "Unavailable" } } : undefined;
    await show(card(), locale);
    await fill(document.querySelector('textarea[name="rationale"]')!, "Keep my reasoning");
    await click(document.querySelector(".ann-side button"));
    expect(document.querySelector("[data-pdf-page]")).toBeNull();
    expect(document.querySelector("[role=alert]")).not.toBeNull();
    status = 200;
    await click(document.querySelector("[role=alert] button"));
    expect(document.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("2");
    expect((document.querySelector('textarea[name="rationale"]') as HTMLTextAreaElement).value).toBe("Keep my reasoning");
  });
  it.each(["ru", "kk"] as const)("opens A/B PDF evidence without extraction reads or changing adjudication (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    const withBoxes: Dispute = { ...dispute, a: { ...dispute.a!, evidence: { page_no: 2, bbox: [10, 20, 30, 40] } }, b: { ...dispute.b!, evidence: { page_no: 3 } } };
    router = (c) => c.url.endsWith("/documents/d1") ? { body: { id: "d1", filename_original: "synthetic.pdf" } } : undefined;
    await show(createElement(DisputeCard, { taskId: "t1", dispute: withBoxes, filename: "synthetic.pdf", adjudicator: "Arbiter" }), locale);
    expect(calls).toEqual([]);
    await fill(document.querySelector('textarea[name="rationale"]')!, "Keep my reasoning");
    const sourceButtons = () => [...document.querySelectorAll<HTMLButtonElement>(".ann-side button")];
    expect(sourceButtons()).toHaveLength(2);
    expect(sourceButtons()[0].getAttribute("aria-label")).toContain(copy.disputeA);
    await click(sourceButtons()[0]);
    expect(document.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("2");
    expect(document.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-bbox")).toBe("[10,20,30,40]");
    expect(document.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-picking")).toBe("false");
    await click(sourceButtons()[1]);
    expect(document.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-page")).toBe("3");
    expect(document.querySelector("[data-pdf-page]")?.getAttribute("data-pdf-bbox")).toBeNull();
    expect((document.querySelector('textarea[name="rationale"]') as HTMLTextAreaElement).value).toBe("Keep my reasoning");
    expect((document.querySelector('input[name="raw"]') as HTMLInputElement).value).toBe("");
    expect(calls.map((c) => c.url)).toEqual(["/api/v1/documents/d1"]);
    expect(calls.every((c) => c.method === "GET")).toBe(true);
  });
  it.each(["ru", "kk"] as const)("retains adjudication draft but fences submit after parent task read fails (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    let status = 200;
    router = (c) => c.url.endsWith("/disputes") ? { body: [dispute] } : c.url.endsWith("/eval/tasks/t1") ? { status, body: status === 200 ? task : { status, title: "Unavailable" } } : undefined;
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }), locale);
    await click(byText("button", copy.sectionDisputes));
    await fill(document.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeB));
    const rationale = document.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Retain parent draft");
    rationale.focus();
    status = 503;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", "t1"] }); });
    await flush();
    expect(document.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(document.activeElement).toBe(rationale);
    expect(rationale.value).toBe("Retain parent draft");
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    await act(async () => document.querySelector(".ann-dispute form:not([data-pdf-navigation])")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    status = 200;
    await act(async () => { await client.refetchQueries({ queryKey: ["annotation-task", "t1"] }); });
    await flush();
    expect(document.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(false);
  });
  it.each(["ru", "kk"] as const)("retains adjudication draft, evidence and focus through a transient refresh (%s)", async (locale) => {
    let status = 200;
    router = (c) => c.url.endsWith("/disputes") ? { status, body: status === 200 ? [dispute] : { status, title: "Unavailable" } } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(document.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeB));
    const rationale = document.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Keep this rationale");
    rationale.focus();
    status = 503;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", "t1"] }); });
    await flush();
    expect(document.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(document.activeElement).toBe(rationale);
    expect(rationale.value).toBe("Keep this rationale");
    expect(document.querySelector(".ann-dispute [role=status]")?.textContent).toContain("2");
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    await act(async () => document.querySelector(".ann-dispute form:not([data-pdf-navigation])")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    status = 200;
    await click(byText("button", copy.refresh));
    expect(document.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(rationale.value).toBe("Keep this rationale");
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(false);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [401, 403, 404].map((status) => ({ locale, status }))))("hides refused dispute data through a failed retry ($status, $locale)", async ({ locale, status: refusedStatus }) => {
    let status = 200;
    router = (c) => c.url.endsWith("/disputes") ? { status, body: status === 200 ? [dispute] : { status, title: "Refused" } } : undefined;
    await show(createElement(AnnotationDisputes, { task }), locale);
    status = refusedStatus;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", "t1"] }); });
    await flush();
    expect(document.querySelector(".ann-dispute")).toBeNull();
    status = 503;
    await click(byText("button", annotationCopy(locale).refresh));
    expect(document.querySelector(".ann-dispute")).toBeNull();
    status = 200;
    await click(byText("button", annotationCopy(locale).refresh));
    expect(document.querySelector(".ann-dispute")).not.toBeNull();
  });
  it.each(["ru", "kk"] as const)("keeps a confirmed adjudication locked when its list refresh fails (%s)", async (locale) => {
    let status = 200;
    router = (c) => {
      if (c.url.endsWith("/disputes")) return { status, body: status === 200 ? [dispute] : { status, title: "Unavailable" } };
      if (c.method === "POST") { status = 503; return { status: 201, body: dispute.a }; }
      return undefined;
    };
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    await fill(document.querySelector('input[name="adjudicator"]')!, "Synthetic arbiter");
    await click(byText("button", copy.takeA));
    await fill(document.querySelector('textarea[name="rationale"]')!, "Confirmed rationale");
    await click(byText("button", copy.adjudicate));
    expect(document.querySelector('textarea[name="rationale"]')).not.toBeNull();
    status = 200;
    await click(byText("button", copy.refresh));
    expect(byText("button", copy.adjudicate).matches(":disabled")).toBe(true);
    await act(async () => document.querySelector(".ann-dispute form:not([data-pdf-navigation])")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect((document.querySelector('textarea[name="rationale"]') as HTMLTextAreaElement).value).toBe("Confirmed rationale");
  });
  it.each(["ru", "kk"] as const)("isolates adjudication drafts when cached tasks share a disputed unit (%s)", async (locale) => {
    const first: TaskDetail = { id: "t1", name: "First", project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open", boq_sample_pages: 2, created_at: "2026-11-11T10:00:00Z", progress: { docs: 1, labelled_by_A: 1, labelled_by_B: 1, disputed: 1, resolved: 0 }, documents: [] };
    const second = { ...first, id: "t2", name: "Second" };
    client.setQueryData(["annotation-disputes", "t1"], [dispute]);
    client.setQueryData(["annotation-disputes", "t2"], [{ ...dispute, a: lab("A", "Second task answer") }]);
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task: first }), locale);
    await click(byText("button", copy.takeB));
    await fill(document.querySelector('textarea[name="rationale"]')!, "First task rationale");
    await show(createElement(AnnotationDisputes, { task: second }), locale);
    expect((document.querySelector('input[name="raw"]') as HTMLInputElement).value).toBe("");
    expect((document.querySelector('textarea[name="rationale"]') as HTMLTextAreaElement).value).toBe("");
    expect(document.querySelector(".ann-dispute [role=status]")?.textContent).toContain(copy.evidenceNone);
    await click(byText("button", copy.takeA));
    expect((document.querySelector('input[name="raw"]') as HTMLInputElement).value).toBe("Second task answer");
  });
  it.each(["ru", "kk"] as const)("fences pending adjudication edits and repeated form submission (%s)", async (locale) => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const send = vi.spyOn(annotationApi, "adjudicate").mockImplementation(async () => { await gate; return dispute.a!; });
    const copy = annotationCopy(locale);
    await show(card(), locale);
    await click(byText("button", copy.takeA));
    await fill(document.querySelector('textarea[name="rationale"]')!, "Synthetic rationale");
    await click(byText("button", copy.adjudicate));
    let disabled: boolean[] = [];
    try {
      disabled = [...document.querySelectorAll(".ann-dispute fieldset input, .ann-dispute fieldset select, .ann-dispute fieldset textarea, .ann-dispute fieldset button")].map((el) => el.matches(":disabled"));
      // Enter / requestSubmit can dispatch submit even when the submit button is disabled.
      await act(async () => document.querySelector(".ann-dispute form:not([data-pdf-navigation])")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    } finally {
      await act(async () => { release(); await gate; });
      await flush();
    }
    expect(disabled.every(Boolean)).toBe(true);
    expect(send).toHaveBeenCalledTimes(1);
    expect(document.querySelector('textarea[name="rationale"]')!.matches(":disabled")).toBe(true);
  });
  it.each(["ru", "kk"] as const)("remembers the submitted adjudicator when the name changes during a request (%s)", async (locale) => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const send = vi.spyOn(annotationApi, "adjudicate").mockImplementation(async () => { await gate; return dispute.a!; });
    const copy = annotationCopy(locale);
    await show(card("Original arbiter"), locale);
    await click(byText("button", copy.takeB));
    await fill(document.querySelector('textarea[name="rationale"]')!, "Synthetic rationale");
    await click(byText("button", copy.adjudicate));
    try { await show(card("Next arbiter"), locale); }
    finally { await act(async () => { release(); await gate; }); await flush(); }
    expect(send.mock.calls[0][1].annotator).toBe("Original arbiter");
    expect(localStorage.getItem("qurylys-adjudicator-name")).toBe("Original arbiter");
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => (["name", "value", "rationale"] as const).map((missing) => ({ locale, missing }))))("focuses the missing adjudication $missing without sending ($locale)", async ({ locale, missing }) => {
    router = (c) => c.url.endsWith("/disputes") ? { body: [dispute] } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationDisputes, { task }), locale);
    const name = host.querySelector<HTMLInputElement>('input[name="adjudicator"]')!;
    const raw = host.querySelector<HTMLInputElement>('input[name="raw"]')!;
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    if (missing !== "name") await fill(name, "Synthetic arbiter");
    if (missing !== "value") await click(byText("button", copy.takeA));
    if (missing !== "rationale") await fill(rationale, "Synthetic rationale");
    const submit = byText("button", copy.adjudicate);
    submit.focus();
    await click(submit);
    const target = missing === "name" ? name : missing === "value" ? raw : rationale;
    expect(document.activeElement).toBe(target);
    expect(target.getAttribute("aria-invalid")).toBe("true");
    const errorId = target.getAttribute("aria-describedby");
    expect(errorId).toBeTruthy();
    expect(document.getElementById(errorId!)?.textContent).toContain(missing === "name" ? copy.adjudicatorRequired : missing === "value" ? copy.valueRequired : copy.rationaleRequired);
    await fill(target, "Synthetic correction");
    expect(target.getAttribute("aria-invalid")).not.toBe("true");
    expect(target.hasAttribute("aria-describedby")).toBe(false);
    expect(host.textContent).not.toContain(missing === "name" ? copy.adjudicatorRequired : missing === "value" ? copy.valueRequired : copy.rationaleRequired);
    if (missing === "name") {
      expect(target.hasAttribute("aria-describedby")).toBe(false);
      expect(host.textContent).not.toContain(copy.adjudicatorRequired);
      expect(raw.value).toBe(dispute.a!.raw_value);
      expect(rationale.value).toBe("Synthetic rationale");
    }
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["A", "B", "not_present"].map((choice) => ({ locale, choice }))))("clears a required-value error after choosing $choice without losing rationale ($locale)", async ({ locale, choice }) => {
    const copy = annotationCopy(locale);
    await show(card(), locale);
    const raw = host.querySelector<HTMLInputElement>('input[name="raw"]')!;
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Synthetic retained rationale");
    await click(byText("button", copy.adjudicate));
    expect(host.textContent).toContain(copy.valueRequired);
    if (choice === "not_present") await fill(host.querySelector('select[name="flag"]')!, choice);
    else await click(byText("button", choice === "A" ? copy.takeA : copy.takeB));
    expect(host.textContent).not.toContain(copy.valueRequired);
    expect(raw.getAttribute("aria-invalid")).toBe("false");
    expect(raw.hasAttribute("aria-describedby")).toBe(false);
    expect(rationale.value).toBe("Synthetic retained rationale");
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });
  it.each(["ru", "kk"] as const)("keeps the rationale error until that field is corrected (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    await show(card(), locale);
    await click(byText("button", copy.takeA));
    await click(byText("button", copy.adjudicate));
    await click(byText("button", copy.takeB));
    expect(host.textContent).toContain(copy.rationaleRequired);
    await fill(host.querySelector('textarea[name="rationale"]')!, "   ");
    expect(host.textContent).toContain(copy.rationaleRequired);
    await fill(host.querySelector('textarea[name="rationale"]')!, "Synthetic corrected rationale");
    expect(host.textContent).not.toContain(copy.rationaleRequired);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["contract_date", "quantity"].map((field) => ({ locale, field }))))("recovers a server-rejected adjudication value ($field, $locale)", async ({ locale, field }) => {
    const copy = annotationCopy(locale);
    const code = field === "contract_date" ? "invalid-date" : "invalid-amount";
    const conflict: Dispute = { ...dispute, unit: { ...dispute.unit, field_name: field, line_key: field === "quantity" ? "p2:r1" : "" } };
    router = (c) => c.method === "POST" ? { status: 422, body: {
      type: "https://x/problems/invalid-label", title: "Invalid label", status: 422,
      detail: "SYNTHETIC ENGLISH VALIDATION DETAIL", errors: [{ ...conflict.unit, code, message: "SYNTHETIC ENGLISH VALIDATION DETAIL" }],
    } } : undefined;
    await show(createElement(DisputeCard, { taskId: "t1", dispute: conflict, filename: "synthetic.pdf", adjudicator: "Synthetic arbiter" }), locale);
    const raw = host.querySelector<HTMLInputElement>('input[name="raw"]')!;
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(raw, "SYNTHETIC INVALID");
    await fill(rationale, "Synthetic reasoning retained");
    const submit = byText("button", copy.adjudicate);
    submit.focus();
    await click(submit);
    expect(document.activeElement).toBe(raw);
    expect(raw.getAttribute("aria-invalid")).toBe("true");
    const errorId = raw.getAttribute("aria-describedby");
    expect(errorId).toBeTruthy();
    expect(document.getElementById(errorId!)?.textContent).toContain(field === "contract_date" ? copy.errInvalid_date : copy.errInvalid_amount);
    expect(host.textContent).not.toContain("SYNTHETIC ENGLISH VALIDATION DETAIL");
    expect(raw.value).toBe("SYNTHETIC INVALID");
    expect(rationale.value).toBe("Synthetic reasoning retained");
    await fill(raw, field === "contract_date" ? "2024-02-29" : "12,5");
    expect(raw.getAttribute("aria-invalid")).not.toBe("true");
    expect(host.querySelector('[data-error-code]')).toBeNull();
    expect(host.textContent).not.toContain("SYNTHETIC ENGLISH VALIDATION DETAIL");
    await act(async () => rationale.focus());
    await fill(rationale, "Edited reasoning");
    expect(document.activeElement).toBe(rationale);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });
  it("shows A and B side by side and requires a rationale before anything is sent", async () => {
    client.setQueryData(["annotation-tasks"], [task]);
    client.setQueryData(["annotation-tasks", "p1"], [task]);
    client.setQueryData(["annotation-scores", "t1"], []);
    router = (c) => c.method === "POST" ? { status: 201, body: {} } : undefined;
    await show(card());
    const sides = document.querySelectorAll(".ann-side");
    expect(sides).toHaveLength(2);
    expect(sides[0].textContent).toContain("ТОО А");
    expect(sides[1].textContent).toContain("ТОО Б");
    expect(sides[0].textContent).toContain("стр. 2");
    await click(byText("button", "Взять значение A"));
    await click(byText("button", "Вынести решение"));
    expect(document.body.textContent).toContain("Обоснование обязательно.");
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    await fill(document.querySelector("textarea")!, "   ");
    await click(byText("button", "Вынести решение"));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    await fill(document.querySelector("textarea")!, "п. 1.1 договора");
    await click(byText("button", "Вынести решение"));
    const post = calls.find((c) => c.method === "POST")!;
    expect(client.getQueryState(["annotation-tasks"])?.isInvalidated).toBe(true);
    expect(client.getQueryState(["annotation-tasks", "p1"])?.isInvalidated).toBe(true);
    expect(client.getQueryState(["annotation-scores", "t1"])?.isInvalidated).toBe(false);
    expect(post.url).toContain("/eval/tasks/t1/adjudications");
    expect(post.body).toMatchObject({ annotator: "Arbiter", unit: dispute.unit, flag: "value", raw_value: "ТОО А", rationale: "п. 1.1 договора" });
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["A", "B", "manual", "edited", "flag", "no-evidence"].map((choice) => ({ locale, choice }))))("keeps adjudication evidence tied to $choice in $locale", async ({ locale, choice }) => {
    const sourceA = { page_no: 1, bbox: [10, 20, 100, 50] as [number, number, number, number], text: "Synthetic A span" };
    const sourceB = { page_no: 3, bbox: [20, 60, 150, 90] as [number, number, number, number], text: "Synthetic B span" };
    const conflict: Dispute = { ...dispute, a: { ...dispute.a!, evidence: sourceA }, b: { ...dispute.b!, evidence: choice === "no-evidence" ? null : sourceB } };
    router = (c) => c.method === "POST" ? { status: 201, body: {} } : undefined;
    await show(createElement(DisputeCard, { taskId: "t1", dispute: conflict, filename: "synthetic.pdf", adjudicator: "Synthetic arbiter" }), locale);
    const take = (side: string) => byText("button", locale === "ru" ? `Взять значение ${side}` : `${side} мәнін алу`);
    if (choice !== "manual") await click(take(choice === "A" ? "A" : "B"));
    if (choice === "manual" || choice === "edited") await fill(document.querySelector('input[name="raw"]')!, "ТОО Синтетический ответ");
    if (choice === "flag") await fill(document.querySelector('select[name="flag"]')!, "not_present");
    await fill(document.querySelector('textarea[name="rationale"]')!, "Synthetic rationale");
    await click(byText("button", locale === "ru" ? "Вынести решение" : "Шешім шығару"));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body.evidence).toEqual(choice === "A" ? sourceA : choice === "B" ? sourceB : null);
    expect(post.body.raw_value).toBe(choice === "flag" ? null : choice === "manual" || choice === "edited" ? "ТОО Синтетический ответ" : choice === "A" ? "ТОО А" : "ТОО Б");
  });
  it("requires an adjudicator name and shows the conflict error from the server", async () => {
    router = (c) => c.method === "POST" ? { status: 409, body: { type: "https://x/problems/adjudicator-conflict", title: "conflict", status: 409 } } : undefined;
    await show(card(""));
    await fill(document.querySelector("textarea")!, "причина");
    await click(byText("button", "Взять значение B"));
    await click(byText("button", "Вынести решение"));
    expect(document.body.textContent).toContain("Укажите имя арбитра.");
    await show(card("Aida"));
    await click(byText("button", "Вынести решение"));
    expect(document.body.textContent).toContain("Арбитр не может быть разметчиком A или B");
  });
  it("renders in KK", async () => {
    await show(card(), "kk");
    expect(document.body.textContent).toContain("A мәнін алу");
    expect(document.body.textContent).toContain("негіздемесі");
  });
});

describe("localized annotation protocol errors", () => {
  it.each((["ru", "kk"] as const).flatMap((locale) => ["contract_v1", "boq_v1"].map((schema) => ({ locale, schema }))))("does not revive corrected server errors ($schema, $locale)", async ({ locale, schema }) => {
    const copy = annotationCopy(locale);
    const lineKey = schema === "boq_v1" ? "p2:r1" : "";
    const fields = schema === "boq_v1" ? ["quantity", "unit_price"] : ["contract_date", "total_amount"];
    formRoute(schema === "boq_v1" ? boqForm() : contractForm());
    const base = router;
    router = (call) => call.method === "POST" && call.url.endsWith("/labels") ? {
      status: 422, body: { status: 422, type: "urn:qurylys:invalid-label", title: "Invalid label", errors:
        fields.map((field_name) => ({ field_name, line_key: lineKey, code: "invalid-value" })),
      },
    } : base(call);
    await show(workspaceEl(), locale);
    if (lineKey) await click(byText("button", copy.addLine));
    for (const field of fields) await fill(unit(`${field}|${lineKey}`), "INVALID");
    await click(byText("button", copy.saveDraft));
    expect(host.querySelectorAll("[data-error-code]")).toHaveLength(2);
    await fill(unit(`${fields[0]}|${lineKey}`), schema === "boq_v1" ? "12" : "2024-02-29");
    expect(host.querySelectorAll("[data-error-code]")).toHaveLength(1);
    expect(unit(`${fields[1]}|${lineKey}`).getAttribute("aria-invalid")).toBe("true");
    await fill(unit(`${fields[1]}|${lineKey}`), "100");
    expect(host.querySelectorAll("[data-error-code]")).toHaveLength(0);
    expect(host.querySelector('[data-problem="invalid-label"]')).toBeNull();
    expect(host.textContent).not.toContain(copy.errFixFields);
    expect(labelPosts()).toHaveLength(1);
    // A fresh rejection must still be shown; editing is not server validation.
    await click(byText("button", copy.saveDraft));
    expect(host.querySelectorAll("[data-error-code]")).toHaveLength(2);
    expect(labelPosts()).toHaveLength(2);
  });
  it.each(["ru", "kk"] as const)("retains the rejected workspace draft and localizes its evidence error (%s)", async (locale) => {
    formRoute(contractForm());
    const base = router;
    router = (call) => call.method === "POST" && call.url.endsWith("/labels") ? {
      status: 422, body: { status: 422, type: "https://x/problems/invalid-label", title: "Invalid label",
        detail: "contract_number: evidence page 3 exceeds 2 pages", errors: [
          { field_name: "contract_number", line_key: "", code: "evidence-page", message: "evidence page 3 exceeds 2 pages" },
        ] },
    } : base(call);
    await show(workspaceEl(), locale);
    await fill(unit("contract_number|"), "Synthetic retained number");
    await click(byText("button", annotationCopy(locale).saveDraft));
    expect(unit("contract_number|").value).toBe("Synthetic retained number");
    expect(host.textContent).toContain(annotationCopy(locale).errEvidencePage);
    expect(host.textContent).not.toContain("evidence page 3 exceeds");
    expect(host.textContent).not.toContain(annotationCopy(locale).draftSaved);
    expect(labelPosts()).toHaveLength(1);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["evidence-page", "page-not-sampled", "invalid-line-key", "unknown-field", "duplicate-unit", "value-required", "future-code"].map((code) => ({ locale, code }))))("localizes $code without raw server details ($locale)", async ({ locale, code }) => {
    const copy = annotationCopy(locale);
    const error = new ApiError(422, { status: 422, type: "https://x/problems/invalid-label", title: "Invalid label", detail: "Private English backend detail", errors: [
      { field_name: "quantity", line_key: "p2:r5", code, message: "Private English backend message" },
      { field_name: "unknown_wire_field", code: "future-code", message: "Internal field diagnostic" },
    ] });
    await show(createElement(AnnotationProblem, { error }), locale);
    const alert = host.querySelector('[role="alert"]')!;
    expect(alert.textContent).toContain(copy.errFixFields);
    const messages: Record<string, string> = {
      "evidence-page": copy.errEvidencePage, "page-not-sampled": copy.errPageNotSampled,
      "invalid-line-key": copy.errLineKey, "unknown-field": copy.errUnknownField,
      "duplicate-unit": copy.errDuplicateUnit, "value-required": copy.errValueRequired,
    };
    expect(alert.textContent).toContain(messages[code] ?? copy.errInvalid_other);
    expect(alert.textContent).toContain(fieldLabel(copy, "quantity"));
    expect(alert.textContent).not.toMatch(/Private|Internal|unknown_wire_field|future-code/);
    expect(alert.querySelectorAll("li")).toHaveLength(2);
    expect(alert.textContent).toContain("p2:r5");
  });
  it.each(["ru", "kk"] as const)("uses a localized fallback for legacy unstructured errors (%s)", async (locale) => {
    const error = new ApiError(422, { status: 422, type: "https://x/problems/invalid-label", title: "Invalid label", detail: "contract_date: value cannot be normalised" });
    await show(createElement(AnnotationProblem, { error }), locale);
    expect(host.textContent).toContain(annotationCopy(locale).invalidValue);
    expect(host.textContent).not.toContain("contract_date");
  });
});

describe("metrics", () => {
  const metric = (over: object = {}) => ({ n: 1234, tp: 1000, fp: 100, fp_wrong: 60, fp_spurious: 40, fn: 134, tn: 0, precision: 0.9091, recall: 0.8818, f1: 0.8952, accuracy: 0.81, ci95: { precision: [0.89, 0.9254], recall: [0.86, 0.9], accuracy: [0.79, 0.83] }, excluded_ambiguous: 2, disputed: 3, pending: 1500, ...over });
  const run = (over: Partial<ScoreRun["result"]> = {}): ScoreRun => ({
    id: "s1", task_id: "t1", mode: "blind", method_filter: null, run_ids: {}, normalization_version: "norm-1", normalization_sha256: "x", matching_version: "m-1", gold_complete: true, created_at: "2026-11-11T10:00:00Z",
    result: { schema: "contract_v1", mode: "blind", assisted_biased: false, gold_complete: true, docs_total: 12, docs_scored: 10, docs_without_extraction: 2, docs_filtered_out: 0, warnings: [],
      groups: { "rule+llm": { docs: 5, fields: { customer: metric({ n: 5 }) } }, rule: { docs: 1234, fields: { customer: metric(), total_amount: metric({ precision: null, recall: null, f1: null, ci95: { precision: null, recall: null, accuracy: null } }) } } }, ...over },
  });
  const metricsTask = (id: string): TaskDetail => ({
    id, name: id, project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open",
    boq_sample_pages: 2, created_at: "2026-11-11T10:00:00Z", documents: [],
    progress: { docs: 1, labelled_by_A: 1, labelled_by_B: 1, disputed: 0, resolved: 1 },
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [
    { olderTime: "2026-11-11T10:00:00Z", newerTime: "2026-11-11T10:01:00Z" },
    { olderTime: "2026-11-11T10:00:00.000001Z", newerTime: "2026-11-11T10:00:00.000002Z" },
    { olderTime: "2026-11-11T10:00:00Z", newerTime: "2026-11-11T10:00:00.000000+00:00" },
  ].flatMap((times) => [false, true].map((observed) => ({ locale, observed, ...times })))))("keeps newer observed scores ahead of a late calculation ($locale, $newerTime, observed=$observed)", async ({ locale, observed, olderTime, newerTime }) => {
    const older = { ...run(), id: "00000000-0000-7000-8000-000000000001", created_at: olderTime };
    // Reverse ID order for the microsecond case: millisecond-only comparison
    // would incorrectly select the older run even with the UUID tie-breaker.
    const newer = { ...run(), id: newerTime.includes(".000002") ? "00000000-0000-7000-8000-000000000000" : "00000000-0000-7000-8000-000000000002", created_at: newerTime, method_filter: "rule" };
    let finish!: (value: ScoreRun) => void;
    let unavailable = false;
    vi.spyOn(annotationApi, "score").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? unavailable ? { status: 503, body: { status: 503, title: "Unavailable" } } : { body: [] } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    // A focus refetch observes a later calculation from another tab while this
    // POST response is delayed. The final reconciliation read then fails.
    await act(async () => { client.setQueryData(["annotation-scores", "t1"], observed ? [newer, older] : [newer]); });
    unavailable = true;
    await act(async () => finish(older));
    await flush();
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe(newer.id);
    expect(host.textContent).toContain(annotationCopy(locale).scoresRefreshFailed);
    expect((client.getQueryData<ScoreRun[]>(["annotation-scores", "t1"]) ?? []).map((score) => score.id)).toEqual([newer.id, older.id]);
    expect(annotationApi.score).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("keeps computed scores scoped to their task on navigation (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    router = (c) => {
      if (c.url.endsWith("/agreement")) return { body: { docs_with_both: 1, fields: [] } };
      if (c.url.endsWith("/scores")) return { body: c.url.includes("/t1/") ? [run()] : [] };
      if (c.method === "POST" && c.url.endsWith("/score")) return { status: 201, body: run() };
      return undefined;
    };
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await fill(document.querySelector('select[name="method-filter"]')!, "rule");
    await click(byText("button", copy.computeMetrics));
    expect(document.querySelector(".ann-score")).not.toBeNull();
    await show(createElement(AnnotationMetrics, { task: metricsTask("t2") }), locale);
    expect(document.querySelector(".ann-score")).toBeNull();
    expect(document.body.textContent).toContain(copy.noScores);
    expect((document.querySelector('select[name="method-filter"]') as HTMLSelectElement).value).toBe("");
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });
  it.each(["ru", "kk"] as const)("submits one append-only score for rapid activation and permits another after settlement (%s)", async (locale) => {
    let finish!: (value: ScoreRun) => void;
    const request = vi.spyOn(annotationApi, "score").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    router = (c) => c.url.endsWith("/agreement") ? { body: { fields: [] } } : c.url.endsWith("/scores") ? { body: [] } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await fill(document.querySelector('select[name="method-filter"]')!, "rule");
    const button = byText("button", annotationCopy(locale).computeMetrics);
    await act(async () => { button.click(); button.click(); });
    await flush();
    expect(request).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenLastCalledWith("t1", "rule");
    expect(button.hasAttribute("disabled")).toBe(true);
    await act(async () => finish(run()));
    await flush();
    await click(byText("button", annotationCopy(locale).computeMetrics));
    expect(request).toHaveBeenCalledTimes(2);
    await act(async () => finish(run()));
  });
  it.each(["ru", "kk"] as const)("releases the score activation guard after failure and respects blocked reads (%s)", async (locale) => {
    const request = vi.spyOn(annotationApi, "score").mockRejectedValueOnce(new Error("synthetic failure")).mockResolvedValue(run());
    router = (c) => c.url.endsWith("/agreement") ? { body: { fields: [] } } : c.url.endsWith("/scores") ? { body: [] } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    expect(document.querySelector('[role="alert"]')).not.toBeNull();
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1"), readBlocked: true }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    expect(request).toHaveBeenCalledTimes(1);
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    expect(request).toHaveBeenCalledTimes(2);
    expect(document.querySelector('[role="alert"]')).toBeNull();
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["network", "decode", "503", "408"].map((failure) => ({ locale, failure }))))("refreshes possibly persisted scores without replaying calculation ($locale, $failure)", async ({ locale, failure }) => {
    let published = false;
    const request = vi.spyOn(annotationApi, "score").mockImplementation(async () => {
      published = true;
      if (failure === "network") throw new TypeError("lost response");
      if (failure === "decode") throw new SyntaxError("invalid JSON response");
      throw new ApiError(Number(failure), { status: Number(failure), title: "Unavailable" });
    });
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? { body: published ? [run()] : [] } : undefined;
    client.setQueryData(["annotation-scores", "t2"], []);
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe("s1");
    expect(host.querySelector("[data-score-uncertain]")).not.toBeNull();
    expect(request).toHaveBeenCalledTimes(1);
    expect(client.getQueryState(["annotation-scores", "t2"])?.isInvalidated).toBe(false);
  });
  it.each(["ru", "kk"] as const)("retains score uncertainty through failed reads and allows GET-only recovery (%s)", async (locale) => {
    let attempted = false;
    let unavailable = true;
    const request = vi.spyOn(annotationApi, "score").mockImplementation(async () => {
      attempted = true;
      throw new TypeError("lost response");
    });
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? attempted && unavailable
        ? { status: 503, body: { status: 503, title: "Unavailable" } }
        : { body: attempted ? [run()] : [] } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", copy.computeMetrics));
    expect(host.querySelector("[data-score-uncertain]")).not.toBeNull();
    unavailable = false;
    await click(host.querySelector("[data-score-uncertain] button"));
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe("s1");
    expect(host.querySelector("[data-score-uncertain]")).not.toBeNull();
    expect(request).toHaveBeenCalledTimes(1);
    request.mockResolvedValue(run());
    await click(byText("button", copy.computeMetrics));
    expect(host.querySelector("[data-score-uncertain]")).toBeNull();
    expect(request).toHaveBeenCalledTimes(2);
  });
  it.each(["ru", "kk"] as const)("does not invent a score or revive refused data after uncertain calculation (%s)", async (locale) => {
    let attempted = false;
    let status = 200;
    vi.spyOn(annotationApi, "score").mockImplementation(async () => {
      attempted = true;
      throw new TypeError("request may not have reached server");
    });
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? status === 200 ? { body: [] }
        : { status, body: { status, title: "Unavailable" } } : undefined;
    const copy = annotationCopy(locale);
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", copy.computeMetrics));
    expect(attempted).toBe(true);
    expect(host.querySelector("[data-score-run]")).toBeNull();
    expect(host.textContent).toContain(copy.noScores);
    for (const refusal of [403, 503]) {
      status = refusal;
      await click(host.querySelector("[data-score-uncertain] button"));
      expect(host.querySelector("[data-score-run]")).toBeNull();
      expect(byText("button", copy.computeMetrics).hasAttribute("disabled")).toBe(true);
      expect(host.querySelector("[data-score-uncertain]")).not.toBeNull();
    }
    expect(annotationApi.score).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("leaves score cache untouched for a definite calculation refusal (%s)", async (locale) => {
    vi.spyOn(annotationApi, "score").mockRejectedValue(new ApiError(422, { status: 422, title: "Invalid input" }));
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? { body: [] } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    const reads = calls.length;
    await click(byText("button", annotationCopy(locale).computeMetrics));
    expect(calls).toHaveLength(reads);
    expect(host.querySelector("[data-score-uncertain]")).toBeNull();
  });
  it.each(["ru", "kk"] as const)("keeps an acknowledged score visible when its list refresh fails and retries only the read (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    let published = false;
    let unavailable = true;
    router = (call) => {
      if (call.url.endsWith("/agreement")) return { body: { fields: [] } };
      if (call.url.endsWith("/scores")) return published && unavailable
        ? { status: 503, body: { status: 503, title: "Unavailable" } }
        : { body: published ? [run()] : [] };
      if (call.method === "POST" && call.url.endsWith("/score")) { published = true; return { status: 201, body: run() }; }
      return undefined;
    };
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", copy.computeMetrics));
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe("s1");
    expect(host.textContent).toContain(copy.scoresRefreshFailed);
    unavailable = false;
    await click(byText("button", copy.refresh));
    expect(host.textContent).not.toContain(copy.scoresRefreshFailed);
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe("s1");
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(1);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [401, 403, 404].map((status) => ({ locale, status }))))("does not revive refused score snapshots after transient failures ($locale, $status)", async ({ locale, status }) => {
    let responseStatus = 200;
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? responseStatus === 200 ? { body: [run()] }
        : { status: responseStatus, body: { status: responseStatus, title: "Unavailable" } } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    expect(host.querySelector("[data-score-run]")).not.toBeNull();
    for (const nextStatus of [status, 503]) {
      responseStatus = nextStatus;
      await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
      await flush();
      expect(host.querySelector("[data-score-run]")).toBeNull();
      expect(host.querySelector('[role="alert"]')).not.toBeNull();
      expect(byText("button", annotationCopy(locale).computeMetrics).hasAttribute("disabled")).toBe(true);
    }
    responseStatus = 200;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
    await flush();
    expect(host.querySelector("[data-score-run]")).not.toBeNull();
    expect(byText("button", annotationCopy(locale).computeMetrics).hasAttribute("disabled")).toBe(false);
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(0);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [401, 403, 404].map((status) => ({ locale, status }))))("retains score refusal across task navigation and transient retries ($locale, $status)", async ({ locale, status }) => {
    let responseStatus = 200;
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? call.url.includes("/t2/") ? { body: [] }
        : responseStatus === 200 ? { body: [run()] }
        : { status: responseStatus, body: { status: responseStatus, title: "Unavailable" } } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    for (const nextStatus of [status, 503]) {
      responseStatus = nextStatus;
      await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
      await flush();
    }
    expect(host.querySelector("[data-score-run]")).toBeNull();
    await show(createElement(AnnotationMetrics, { task: metricsTask("t2") }), locale);
    expect(byText("button", annotationCopy(locale).computeMetrics).hasAttribute("disabled")).toBe(false);
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    expect(host.querySelector("[data-score-run]")).toBeNull();
    expect(byText("button", annotationCopy(locale).computeMetrics).hasAttribute("disabled")).toBe(true);
    responseStatus = 200;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
    await flush();
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe("s1");
    expect(byText("button", annotationCopy(locale).computeMetrics).hasAttribute("disabled")).toBe(false);
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(0);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => [401, 403, 404].flatMap((status) => [false, true].map((transient) => ({ locale, status, transient })))))("keeps refused scores hidden when an earlier calculation finishes ($locale, $status, retry503=$transient)", async ({ locale, status, transient }) => {
    let responseStatus = 200;
    let finish!: (value: ScoreRun) => void;
    vi.spyOn(annotationApi, "score").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? responseStatus === 200 ? { body: [run()] }
        : { status: responseStatus, body: { status: responseStatus, title: "Unavailable" } } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    const copy = annotationCopy(locale);
    await click(byText("button", copy.computeMetrics));
    responseStatus = status;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
    await flush();
    expect(host.querySelector("[data-score-run]")).toBeNull();
    // A failed retry must retain the refusal even after the original POST succeeds.
    if (transient) {
      responseStatus = 503;
      await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
      await flush();
    }
    const updates = client.getQueryState(["annotation-scores", "t1"])!.dataUpdateCount;
    await act(async () => finish({ ...run(), id: "late-score" }));
    await flush();
    expect(host.querySelector("[data-score-run]")).toBeNull();
    expect(byText("button", copy.computeMetrics).hasAttribute("disabled")).toBe(true);
    expect(client.getQueryState(["annotation-scores", "t1"])!.dataUpdateCount).toBe(updates);
    responseStatus = 200;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
    await flush();
    expect(host.querySelector("[data-score-run]")?.getAttribute("data-score-run")).toBe("s1");
    expect(byText("button", copy.computeMetrics).hasAttribute("disabled")).toBe(false);
    expect(annotationApi.score).toHaveBeenCalledTimes(1);
  });
  it.each(["ru", "kk"] as const)("honors a refused read before the mutation observer renders (%s)", async (locale) => {
    let responseStatus = 200;
    let finish!: (value: ScoreRun) => void;
    vi.spyOn(annotationApi, "score").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? responseStatus === 200 ? { body: [run()] }
        : { status: responseStatus, body: { status: responseStatus, title: "Unavailable" } } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    const updates = client.getQueryState(["annotation-scores", "t1"])!.dataUpdateCount;
    responseStatus = 403;
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] });
      finish({ ...run(), id: "late-score" });
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    await flush();
    expect(client.getQueryState(["annotation-scores", "t1"])!.dataUpdateCount).toBe(updates);
    expect(host.querySelector("[data-score-run]")).toBeNull();
  });
  it.each(["ru", "kk"] as const)("shows a newer stored score after a successful refresh (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    let stored = run();
    router = (c) => {
      if (c.url.endsWith("/agreement")) return { body: { docs_with_both: 1, fields: [] } };
      if (c.url.endsWith("/scores")) return { body: [stored] };
      if (c.method === "POST" && c.url.endsWith("/score")) return { status: 201, body: run() };
      return undefined;
    };
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", copy.computeMetrics));
    stored = { ...run({ gold_complete: false, assisted_biased: true }), id: "s2", normalization_version: "norm-new" };
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
    await flush();
    expect(document.querySelector(".ann-score")?.textContent).toContain("norm-new");
    expect(document.querySelector('[data-banner="gold_incomplete"]')).not.toBeNull();
    expect(document.querySelector('[data-banner="assisted_biased"]')).not.toBeNull();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });
  it.each(["ru", "kk"] as const)("does not restore a previous task when its pending calculation finishes (%s)", async (locale) => {
    let finish!: (value: ScoreRun) => void;
    vi.spyOn(annotationApi, "score").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    router = (c) => c.url.endsWith("/agreement") ? { body: { fields: [] } } : c.url.endsWith("/scores") ? { body: [] } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    await show(createElement(AnnotationMetrics, { task: metricsTask("t2") }), locale);
    expect(byText("button", annotationCopy(locale).computeMetrics).hasAttribute("disabled")).toBe(false);
    await act(async () => finish(run()));
    await flush();
    expect(document.querySelector(".ann-score")).toBeNull();
    expect(document.body.textContent).toContain(annotationCopy(locale).noScores);
    expect(client.getQueryData(["annotation-scores", "t2"])).toEqual([]);
  });
  it.each(["ru", "kk"] as const)("honors an empty successful score-list refresh (%s)", async (locale) => {
    let stored: ScoreRun[] = [run()];
    router = (c) => c.url.endsWith("/agreement") ? { body: { fields: [] } } : c.url.endsWith("/scores") ? { body: stored } : c.url.endsWith("/score") ? { status: 201, body: run() } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    await click(byText("button", annotationCopy(locale).computeMetrics));
    stored = [];
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-scores", "t1"] }); });
    await flush();
    expect(document.querySelector(".ann-score")).toBeNull();
    expect(document.body.textContent).toContain(annotationCopy(locale).noScores);
  });
  it.each(["ru", "kk"] as const)("shows stored accuracy and its CI, including zero and unavailable values (%s)", async (locale) => {
    const snapshot = run();
    snapshot.result.groups = { rule: { docs: 3, fields: {
      customer: metric({ accuracy: 0.123, ci95: { accuracy: [0.01, 0.456] } }),
      contractor: metric({ accuracy: 0, ci95: { accuracy: [0, 0.2] } }),
      currency: metric({ accuracy: null, ci95: {} }),
    } } };
    await show(createElement(ScoreView, { run: snapshot }), locale);
    const table = document.querySelector('[data-group="rule"] table')!;
    const headers = [...table.querySelectorAll("thead th")].map((cell) => cell.textContent ?? "");
    const accuracy = headers.findIndex((label) => label.includes("accuracy") && !label.includes("95%"));
    const interval = headers.findIndex((label) => label.includes("accuracy") && label.includes("95%"));
    expect(accuracy).toBeGreaterThan(0);
    expect(interval).toBeGreaterThan(accuracy);
    const rows = [...table.querySelectorAll("tbody tr")].map((row) => [...row.children].map((cell) => cell.textContent));
    expect(rows.map((row) => row[accuracy])).toEqual(["12,3 %", "0,0 %", "—"]);
    expect(rows.map((row) => row[interval])).toEqual(["1,0 % – 45,6 %", "0,0 % – 20,0 %", "—"]);
  });
  it.each(["ru", "kk"] as const)("localizes method choices and unknown saved groups without changing wire filters (%s)", async (locale) => {
    const expected = locale === "ru"
      ? ["Все прогоны", "Правила (rule)", "Правила + LLM (rule+llm)", "Неизвестный метод"]
      : ["Барлық іске қосулар", "Ережелер (rule)", "Ережелер + LLM (rule+llm)", "Белгісіз әдіс"];
    const snapshot = run();
    const unknown = "future_method_internal";
    snapshot.method_filter = unknown;
    snapshot.result.groups = { [unknown]: snapshot.result.groups.rule };
    snapshot.result.by_document_language = { [unknown]: { ru: snapshot.result.groups[unknown] } };
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } }
      : call.url.endsWith("/scores") ? { body: [snapshot] }
      : call.url.endsWith("/score") ? { status: 201, body: snapshot } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    const select = document.querySelector<HTMLSelectElement>('select[name="method-filter"]')!;
    expect([...select.options].map((option) => option.textContent)).toEqual(expected.slice(0, 3));
    expect(document.querySelector("[data-score-method]")?.textContent).toContain(expected[3]);
    expect(document.querySelector(`[data-group="${unknown}"] h3`)?.textContent).toContain(expected[3]);
    expect(document.querySelector(`[data-group="${unknown}:ru"] h3`)?.textContent).toContain(expected[3]);
    expect(host.textContent).not.toContain(unknown);
    for (const method of ["rule", "rule+llm", ""]) {
      await fill(select, method);
      await click(byText("button", annotationCopy(locale).computeMetrics));
      expect(calls.filter((call) => call.method === "POST").at(-1)?.body).toEqual(method ? { method_filter: method } : {});
    }
    expect(snapshot.method_filter).toBe(unknown);
    expect(Object.keys(snapshot.result.groups)).toEqual([unknown]);
  });
  it.each(["ru", "kk"] as const)("attributes stored scores to their saved method filter (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    const snapshot = { ...run({ docs_filtered_out: 1234 }), method_filter: "rule+llm" };
    router = (call) => call.url.endsWith("/agreement") ? { body: { fields: [] } } : call.url.endsWith("/scores") ? { body: [snapshot] } : undefined;
    await show(createElement(AnnotationMetrics, { task: metricsTask("t1") }), locale);
    const method = () => document.querySelector('[data-score-method]')?.textContent;
    expect(method()).toContain(copy.groupRuleLlm);
    expect(document.querySelector('[data-score-filtered]')?.textContent).toContain("1 234");
    await fill(document.querySelector('select[name="method-filter"]')!, "rule");
    expect(method()).toContain(copy.groupRuleLlm);
    expect(calls.every((call) => call.method === "GET")).toBe(true);
    await show(createElement(ScoreView, { run: { ...snapshot, method_filter: null } }), locale);
    expect(method()).toContain(copy.methodAll);
  });
  it("formats percent, intervals and thousands, with rule before rule+llm", async () => {
    await show(createElement(ScoreView, { run: run() }));
    const groups = [...document.querySelectorAll("[data-group]")].map((g) => g.getAttribute("data-group"));
    expect(groups).toEqual(["rule", "rule+llm"]);
    const row = [...document.querySelectorAll('[data-group="rule"] tbody tr')][0];
    const cells = [...row.querySelectorAll("th,td")].map((c) => c.textContent);
    expect(cells[0]).toBe("Заказчик");
    expect(cells[1]).toBe("1 234");
    expect(cells.slice(2, 5)).toEqual(["90,9 %", "88,2 %", "89,5 %"]);
    expect(cells[6]).toBe("89,0 % – 92,5 %");
    expect(cells[13]).toBe("3 / 1 500");
    const empty = [...document.querySelectorAll('[data-group="rule"] tbody tr')][1];
    expect(empty.textContent).toContain("—");
    expect(document.querySelector("[data-banner]")).toBeNull();
    expect(document.body.textContent).toContain("Правила (rule)");
    expect(document.body.textContent).toContain("Правила + LLM (rule+llm)");
  });
  it("shows banners for incomplete gold and assisted bias, localized", async () => {
    await show(createElement(ScoreView, { run: run({ gold_complete: false, assisted_biased: true, warnings: ["gold_incomplete", "assisted_labels_biased"] }) }));
    expect(document.querySelector('[data-banner="gold_incomplete"]')?.textContent).toContain("Эталон неполный");
    expect(document.querySelector('[data-banner="assisted_biased"]')?.textContent).toContain("смещены");
    await show(createElement(ScoreView, { run: run({ gold_complete: false, assisted_biased: true }) }), "kk");
    expect(document.querySelector('[data-banner="gold_incomplete"]')?.textContent).toContain("Эталон толық емес");
    expect(document.querySelector('[data-banner="assisted_biased"]')?.textContent).toContain("ығысқан");
  });
  it("shows the single-annotator banner in scores and hides kappa/agreement for single tasks", async () => {
    await show(createElement(ScoreView, { run: run({ single_annotator: true, warnings: ["single_annotator_no_agreement"] }) }));
    expect(document.querySelector('[data-banner="single_annotator"]')?.textContent).toBe("Один разметчик: согласованность не измерялась");
    await show(createElement(ScoreView, { run: run({ single_annotator: true }) }), "kk");
    expect(document.querySelector('[data-banner="single_annotator"]')?.textContent).toContain("Бір белгілеуші");
    const detail: TaskDetail = { id: "t1", name: "P", project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open", boq_sample_pages: 2, annotators_required: 1, created_at: "2026-11-11T10:00:00Z", progress: { docs: 1, labelled_by_A: 1, labelled_by_B: 0, disputed: 0, resolved: 1 }, documents: [] };
    router = (c) => {
      if (c.url.endsWith("/eval/tasks/t1")) return { body: detail };
      if (c.url.endsWith("/agreement")) return { body: { applicable: false, reason: "single_annotator", docs_with_both: null, fields: [] } };
      if (c.url.endsWith("/scores")) return { body: [] };
      if (c.url.endsWith("/disputes")) return { body: [] };
      return undefined;
    };
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }));
    await click(byText("button", "Согласие и метрики"));
    expect(document.querySelector('[data-banner="single_annotator"]')).not.toBeNull();
    expect(document.body.textContent).not.toContain("Каппа Коэна");
    expect(document.querySelector('[role="tabpanel"]:not([hidden]) table')).toBeNull();
  });
  it("computes metrics on button click and lists agreement with kappa", async () => {
    const detail: TaskDetail = { id: "t1", name: "P", project_id: "p1", schema: "contract_v1", mode: "blind", guideline_version: "ag-1", status: "open", boq_sample_pages: 2, created_at: "2026-11-11T10:00:00Z", progress: { docs: 1, labelled_by_A: 1, labelled_by_B: 1, disputed: 0, resolved: 0 }, documents: [] };
    let scored = false;
    router = (c) => {
      if (c.url.endsWith("/eval/tasks/t1")) return { body: detail };
      if (c.url.endsWith("/agreement")) return { body: { docs_with_both: 1500, fields: [{ field_name: "currency", n: 1500, agreed: 1400, percent: 0.9333, kappa: 0.61 }] } };
      if (c.url.endsWith("/scores")) return { body: scored ? [run()] : [] };
      if (c.url.endsWith("/score") && c.method === "POST") { scored = true; return { status: 201, body: run() }; }
      if (c.url.endsWith("/disputes")) return { body: [] };
      return undefined;
    };
    await show(createElement(AnnotationTaskPage, { taskId: "t1" }));
    await click(byText("button", "Споры и арбитраж"));
    expect(document.body.textContent).toContain("Нет спорных единиц");
    await click(byText("button", "Согласие и метрики"));
    expect(document.body.textContent).toContain("93,3 %");
    expect(document.body.textContent).toContain("0,61");
    expect(document.body.textContent).toContain("1 500");
    expect(document.body.textContent).toContain("Метрики ещё не рассчитывались.");
    await click(byText("button", "Рассчитать метрики"));
    expect(scored).toBe(true);
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({});
    expect(document.querySelector('[data-group="rule"]')).not.toBeNull();
  });
});

describe("lab tabs and guidelines", () => {
  it("shows the bilingual annotation tab as current", async () => {
    await show(createElement(ResearchTabs));
    const link = document.querySelector('a[href="/research/annotation"]')!;
    expect(link.textContent).toBe("Разметка / Белгілеу");
    expect(link.getAttribute("aria-current")).toBe("page");
    expect(document.querySelector('a[href="/research"]')?.getAttribute("aria-current")).toBeNull();
  });
  it("renders the guideline markdown as elements, not HTML", async () => {
    router = (c) => c.url.endsWith("ANNOTATION_GUIDELINES.md") ? { body: null } : undefined;
    vi.stubGlobal("fetch", async () => new Response("# Руководство\n\n## 1. Правила\n\n| a | b |\n|---|---|\n| x | `y` |\n\n<img src=x onerror=alert(1)>", { status: 200 }));
    await show(createElement(AnnotationGuidelines));
    expect(document.querySelector("h2")?.textContent).toBe("Руководство");
    expect(document.querySelector("table td code")?.textContent).toBe("y");
    expect(document.querySelector("img")).toBeNull();
    expect(document.body.textContent).toContain("<img src=x");
  });
});


describe("annotation current-page attachment readiness", () => {
  it.each((["ru", "kk"] as const).flatMap((locale) => ["contract-comment", "contract-evidence", "boq-evidence"].map((kind) => ({ locale, kind }))))("does not silently discard a new blank cell's metadata ($kind, $locale)", async ({ locale, kind }) => {
    const copy = annotationCopy(locale);
    formRoute(kind === "boq-evidence" ? boqForm() : contractForm());
    await show(workspaceEl(), locale);
    if (kind === "boq-evidence") await click(byText("button", copy.addLine));
    const key = kind === "boq-evidence" ? "quantity|p2:r1" : "customer|";
    await act(async () => unit(key).focus());
    if (kind === "contract-comment") await fill(host.querySelector('[name="comment-customer"]')!, "SYNTHETIC NOTE");
    else await click(document.querySelector("#mock-pick"));
    await click(byText("button", copy.saveDraft));
    expect(unit(key).getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(unit(key));
    expect(labelPosts()).toHaveLength(0);
    expect(host.querySelector(".ann-form")?.textContent).not.toContain(copy.draftSaved);
    expect(host.textContent).toContain(copy.draftValueRequired);
    await fill(unit(key), kind === "boq-evidence" ? "12" : "SYNTHETIC PARTY");
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()).toHaveLength(1);
    const label = labelPosts()[0].body.labels.find((item: { field_name: string; line_key: string }) => `${item.field_name}|${item.line_key}` === key);
    expect(label).toMatchObject(kind === "contract-comment" ? { comment: "SYNTHETIC NOTE" } : { evidence: { page_no: 3, bbox: [10, 20, 110, 60] } });
    expect(host.querySelector(".ann-form")?.textContent).toContain(copy.draftSaved);
  });
  it.each(["ru", "kk"] as const)("allows explicit absence with metadata and ignores blank untouched cells (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    await fill(host.querySelector('[name="comment-contractor"]')!, "   ");
    await fill(host.querySelector('[name="comment-customer"]')!, "SYNTHETIC ABSENCE NOTE");
    await act(async () => unit("customer|").focus());
    await click(document.querySelector("#mock-pick"));
    await click(unit("customer|").parentElement!.querySelector("button[aria-pressed]"));
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()).toHaveLength(1);
    expect(labelPosts()[0].body.labels).toEqual([expect.objectContaining({
      field_name: "customer", flag: "not_present", comment: "SYNTHETIC ABSENCE NOTE", evidence: { page_no: 3, bbox: [10, 20, 110, 60] },
    })]);
    expect(host.querySelector(".ann-form")?.textContent).toContain(copy.draftSaved);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["clear-evidence", "add-line"].map((change) => ({ locale, change }))))("clears saved confirmation after unsaved $change ($locale)", async ({ locale, change }) => {
    const copy = annotationCopy(locale);
    formRoute(change === "add-line" ? boqForm() : contractForm());
    await show(workspaceEl(), locale);
    if (change === "add-line") await click(byText("button", copy.addLine));
    else {
      await fill(unit("customer|"), "SYNTHETIC PARTY");
      await act(async () => unit("customer|").focus());
      await click(document.querySelector("#mock-pick"));
    }
    await click(byText("button", copy.saveDraft));
    expect(host.querySelector(".ann-form")?.textContent).toContain(copy.draftSaved);
    await click(byText("button", change === "add-line" ? copy.addLine : copy.evidenceClear));
    expect(host.querySelector(".ann-form")?.textContent).not.toContain(copy.draftSaved);
    expect(labelPosts()).toHaveLength(1);
    await click(byText("button", copy.saveDraft));
    expect(host.querySelector(".ann-form")?.textContent).toContain(copy.draftSaved);
    expect(labelPosts()).toHaveLength(2);
    if (change === "clear-evidence") expect(labelPosts()[1].body.labels[0].evidence).toBeNull();
    else expect(labelPosts()[1].body.labels.map((label: { line_key: string }) => label.line_key)).toEqual(["p2:r1", "p2:r2"]);
  });
  it.each(["ru", "kk"] as const)("disables attachment while no page is visible and recovers without losing evidence (%s)", async (locale) => {
    formRoute(contractForm());
    const copy = annotationCopy(locale);
    await show(workspaceEl(), locale);
    await fill(unit("customer|"), "SYNTHETIC PARTY");
    await act(async () => unit("customer|").focus());
    await click(document.querySelector("#mock-pick"));
    const attach = () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.startsWith(copy.evidenceAttachPage))!;
    expect(attach().disabled).toBe(false);
    await click(document.querySelector("#mock-page-pending"));
    expect(attach().disabled).toBe(true);
    await click(attach());
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()[0].body.labels[0].evidence).toEqual({ page_no: 3, bbox: [10, 20, 110, 60] });
    await click(document.querySelector("#mock-page-two"));
    expect(attach().disabled).toBe(false);
    await click(attach());
    await click(byText("button", copy.saveDraft));
    expect(labelPosts()[1].body.labels[0].evidence).toEqual({ page_no: 2 });
  });
});


describe("stale draft after another tab submits", () => {
  for (const locale of ["ru", "kk"] as const) {
    for (const schema of ["contract_v1", "boq_v1"] as const) {
      for (const failedRead of [false, true]) {
        it(`${locale}/${schema}: locks rejected draft with ${failedRead ? "failed" : "fresh"} GET`, async () => {
          const copy = annotationCopy(locale);
          const form = schema === "contract_v1" ? contractForm : boqForm;
          formRoute(form());
          const base = router;
          let rejected = false;
          const field = schema === "contract_v1" ? "contract_number" : "item_code";
          const line = schema === "contract_v1" ? "" : "p2:r1";
          const server = form({ submitted: true, labels: [{
            id: "submitted-current", document_id: "d1", annotator: "Aida", role: "A", field_name: field, line_key: line,
            flag: "value", raw_value: "SERVER-SUBMITTED", canonical_value: "server-submitted", evidence: { page_no: 1 },
            mode: "blind", guideline_version: "ag-1", rationale: null, comment: null, supersedes_id: null,
            submitted: true, created_at: "2026-11-12T10:00:00Z",
          }] });
          router = (call) => {
            if (call.method === "POST" && call.url.includes("/labels")) {
              rejected = true;
              return { status: 409, body: { status: 409, title: "Assignment already submitted", type: "urn:qurylys:assignment-already-submitted" } };
            }
            if (rejected && FORM_URL.test(call.url)) return failedRead
              ? { status: 503, body: { status: 503, title: "Synthetic read failure" } }
              : { body: server };
            return base(call);
          };
          await show(workspaceEl(), locale);
          if (schema === "boq_v1") await click(byText("button", copy.addLine));
          const key = `${field}|${line}`;
          await fill(unit(key), "UNSAVED-STALE-DRAFT");
          await click(byText("button", copy.saveDraft));
          expect(labelPosts()).toHaveLength(1);
          expect(unit(key).matches(":disabled")).toBe(true);
          expect(host.textContent).toContain(copy.alreadySubmitted);
          expect(host.querySelector(".ann-form")?.textContent).not.toContain(copy.draftSaved);
          expect(host.textContent).not.toContain(copy.submittedOk);
          expect(host.textContent).not.toContain(copy.saveDraft);
          expect(host.querySelector('[data-pdf-picking]')?.getAttribute("data-pdf-picking")).toBe("false");
          expect(calls.filter((c) => FORM_URL.test(c.url))).toHaveLength(2);
          if (failedRead) {
            expect(host.textContent).toContain(copy.formRefreshFailed);
            expect(host.textContent).toContain(copy.errAlreadySubmitted);
            expect(unit(key).value).toBe("UNSAVED-STALE-DRAFT");
            // The rejected draft stays visible, explicitly unsaved, until the server is readable.
            router = (call) => FORM_URL.test(call.url) ? { body: server } : base(call);
            await click(byText("button", copy.refresh));
          }
          expect(unit(key).value).toBe("SERVER-SUBMITTED");
          expect(labelPosts()).toHaveLength(1);
        });
      }
    }
  }
});


describe("incomplete annotation keyboard recovery", () => {
  it.each((["ru", "kk"] as const).flatMap((locale) => ["contract", "boq"].map((kind) => ({ locale, kind }))))("retains unrelated missing decisions and their accessible explanation ($kind, $locale)", async ({ locale, kind }) => {
    const copy = annotationCopy(locale);
    formRoute(kind === "contract" ? contractForm() : boqForm());
    await show(workspaceEl(), locale);
    if (kind === "boq") await click(byText("button", copy.addLine));
    await click(byText("button", copy.submit));
    const first = unit(kind === "contract" ? "contract_number|" : "item_code|p2:r1");
    const other = unit(kind === "contract" ? "customer|" : "quantity|p2:r1");
    const gaps = () => host.querySelectorAll('[data-testid="missing-fields"] li').length;
    const count = gaps();
    expect(document.getElementById(first.getAttribute("aria-describedby") ?? "")?.textContent).toBe(copy.missingHelp);
    // Whitespace, comments and PDF evidence are not a decision.
    await fill(first, "   ");
    await fill(host.querySelector("textarea")!, "Synthetic missing-field note");
    await act(async () => first.focus());
    await click(host.querySelector("#mock-pick"));
    expect(gaps()).toBe(count);
    expect(first.getAttribute("aria-invalid")).toBe("true");
    await fill(first, "SYNTHETIC");
    expect(gaps()).toBe(count - 1);
    expect(first.getAttribute("aria-invalid")).toBe("false");
    expect(first.hasAttribute("aria-describedby")).toBe(false);
    expect(other.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(other.getAttribute("aria-describedby") ?? "")?.textContent).toBe(copy.missingHelp);
    const flags = other.parentElement!.querySelectorAll("button[aria-pressed]");
    await click(flags[0]);
    expect(gaps()).toBe(count - 2);
    expect(other.getAttribute("aria-invalid")).toBe("false");
    if (kind === "boq") {
      await click(byText("button", copy.addLine));
      expect(gaps()).toBe(count - 2);
      await click(host.querySelector(`button[aria-label="${copy.removeLine} p2:r2"]`));
      expect(gaps()).toBe(count - 2);
    }
    expect(labelPosts()).toHaveLength(0);
  });
  it.each(["ru", "kk"] as const)("keeps other rows' gaps when removing an unsaved row (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    formRoute(boqForm());
    await show(workspaceEl(), locale);
    await click(byText("button", copy.addLine));
    await click(byText("button", copy.addLine));
    await click(byText("button", copy.submit));
    expect(host.querySelectorAll('[data-testid="missing-fields"] li')).toHaveLength(12);
    await click(host.querySelector(`button[aria-label="${copy.removeLine} p2:r1"]`));
    expect(host.querySelectorAll('[data-testid="missing-fields"] li')).toHaveLength(6);
    expect(unit("quantity|p2:r2").getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(unit("quantity|p2:r2").getAttribute("aria-describedby")!)?.textContent).toBe(copy.missingHelp);
    await click(host.querySelector(`button[aria-label="${copy.removeLine} p2:r2"]`));
    expect(host.querySelector('[data-testid="missing-fields"]')).toBeNull();
    expect(labelPosts()).toHaveLength(0);
  });
  it.each(["ru", "kk"] as const)("keeps server-reported missing decisions until that decision changes (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    formRoute(contractForm());
    const base = router;
    router = (c) => c.method === "POST" && c.url.includes("/labels")
      ? { status: 422, body: { type: "urn:qurylys:incomplete-submission", status: 422, missing: ["customer", "completion_deadline"] } }
      : base(c);
    await show(workspaceEl(), locale);
    for (const field of CONTRACT) await fill(unit(`${field}|`), "SYNTHETIC");
    await click(byText("button", copy.submit));
    await fill(host.querySelector('[name="comment-customer"]')!, "Synthetic comment");
    expect(host.querySelectorAll('[data-testid="missing-fields"] li')).toHaveLength(2);
    await fill(unit("customer|"), "Corrected synthetic party");
    expect(host.querySelectorAll('[data-testid="missing-fields"] li')).toHaveLength(1);
    expect(unit("completion_deadline|").getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(unit("completion_deadline|").getAttribute("aria-describedby")!)?.textContent).toBe(copy.missingHelp);
    await click(unit("completion_deadline|").parentElement!.querySelectorAll("button[aria-pressed]")[1]);
    expect(host.querySelector('[data-testid="missing-fields"]')).toBeNull();
    expect(labelPosts()).toHaveLength(1);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["contract", "boq", "empty-boq"].map((kind) => ({ locale, kind }))))("focuses the first missing decision ($kind, $locale)", async ({ locale, kind }) => {
    const copy = annotationCopy(locale);
    formRoute(kind === "contract" ? contractForm() : boqForm());
    await show(workspaceEl(), locale);
    if (kind === "boq") await click(byText("button", copy.addLine));
    if (kind === "contract") await fill(unit("contract_number|"), "SYNTHETIC-12");
    const submit = byText("button", copy.submit);
    await act(async () => submit.focus());
    await click(submit);
    const target = kind === "empty-boq" ? byText("button", copy.addLine)
      : unit(kind === "contract" ? "contract_date|" : "item_code|p2:r1");
    expect(host.querySelector('[data-testid="missing-fields"]')).not.toBeNull();
    expect(document.activeElement).toBe(target);
    expect(labelPosts()).toHaveLength(0);
    if (kind !== "empty-boq") {
      expect(target.getAttribute("aria-invalid")).toBe("true");
      await fill(target, kind === "contract" ? "12.11.2026" : "SYNTHETIC-CODE");
      expect(target.getAttribute("aria-invalid")).toBe("false");
    } else {
      expect(document.getElementById(target.getAttribute("aria-describedby")!)?.textContent).toBe(copy.missingNoLines);
      await click(target);
      expect(target.hasAttribute("aria-describedby")).toBe(false);
      expect(host.querySelector('[data-testid="missing-fields"]')).toBeNull();
    }
  });
});

describe("annotation rejection ownership", () => {
  it.each((["ru", "kk"] as const).flatMap((locale) => ["contract", "boq"].map((kind) => ({ locale, kind }))))("retains an invalid evidence page through text and same-page box edits ($kind, $locale)", async ({ locale, kind }) => {
    const copy = annotationCopy(locale);
    const key = kind === "contract" ? "customer|" : "quantity|p2:r1";
    formRoute(kind === "contract" ? contractForm({ pages: 2 }) : boqForm({ pages: 2 }));
    const base = router;
    router = (call) => call.method === "POST" && call.url.endsWith("/labels")
      ? { status: 422, body: { status: 422, type: "urn:qurylys:invalid-label", errors: [{ field_name: kind === "contract" ? "customer" : "quantity", line_key: kind === "contract" ? "" : "p2:r1", code: "evidence-page" }] } }
      : base(call);
    await show(workspaceEl(), locale);
    if (kind === "boq") await click(byText("button", copy.addLine));
    await fill(unit(key), kind === "contract" ? "SYNTHETIC PARTY" : "12");
    await act(async () => unit(key).focus());
    await click(host.querySelector("#mock-pick"));
    await click(byText("button", copy.saveDraft));
    const errorId = unit(key).getAttribute("aria-describedby")!;
    await fill(host.querySelector('[name="evidence-text"]')!, "SYNTHETIC SPAN");
    expect(unit(key).getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(errorId)?.textContent).toBe(copy.errEvidencePage);
    await click(host.querySelector("#mock-pick"));
    expect(unit(key).getAttribute("aria-invalid")).toBe("true");
    expect(host.textContent).toContain(copy.errFixFields);
    expect(labelPosts()).toHaveLength(1);
    await click(host.querySelector("#mock-pick-two"));
    expect(unit(key).getAttribute("aria-invalid")).toBe("false");
    expect(document.getElementById(errorId)).toBeNull();
    expect(unit(key).value).toBe(kind === "contract" ? "SYNTHETIC PARTY" : "12");
    expect(labelPosts()).toHaveLength(1);
  });
  it.each((["ru", "kk"] as const).flatMap((locale) => ["contract", "boq"].map((kind) => ({ locale, kind }))))("keeps value errors through metadata edits ($kind, $locale)", async ({ locale, kind }) => {
    const copy = annotationCopy(locale);
    const field = kind === "contract" ? "contract_date" : "quantity";
    const line = kind === "contract" ? "" : "p2:r1";
    const key = `${field}|${line}`;
    formRoute(kind === "contract" ? contractForm() : boqForm());
    const base = router;
    router = (call) => call.method === "POST" && call.url.endsWith("/labels")
      ? { status: 422, body: { status: 422, type: "urn:qurylys:invalid-label", errors: [{ field_name: field, line_key: line, code: kind === "contract" ? "invalid-date" : "invalid-decimal" }] } }
      : base(call);
    await show(workspaceEl(), locale);
    if (line) await click(byText("button", copy.addLine));
    await fill(unit(key), "SYNTHETIC-INVALID");
    await click(byText("button", copy.saveDraft));
    const errorId = unit(key).getAttribute("aria-describedby")!;
    expect(document.getElementById(errorId)).not.toBeNull();
    await act(async () => unit(key).focus());
    if (!line) await fill(host.querySelector(`[name="comment-${field}"]`)!, "SYNTHETIC COMMENT");
    await click(host.querySelector("#mock-pick-two"));
    await fill(host.querySelector('[name="evidence-text"]')!, "SYNTHETIC SPAN");
    await click(byText("button", copy.evidenceClear));
    expect(unit(key).getAttribute("aria-invalid")).toBe("true");
    expect(unit(key).getAttribute("aria-describedby")).toBe(errorId);
    expect(document.getElementById(errorId)).not.toBeNull();
    expect(host.textContent).toContain(copy.errFixFields);
    expect(labelPosts()).toHaveLength(1);
    await fill(unit(key), kind === "contract" ? "2024-02-29" : "12");
    expect(unit(key).getAttribute("aria-invalid")).toBe("false");
    expect(document.getElementById(errorId)).toBeNull();
    expect(labelPosts()).toHaveLength(1);
  });

  it.each(["ru", "kk"] as const)("retains evidence errors until evidence is edited (%s)", async (locale) => {
    const copy = annotationCopy(locale);
    formRoute(contractForm());
    const base = router;
    router = (call) => call.method === "POST" && call.url.endsWith("/labels")
      ? { status: 422, body: { status: 422, type: "urn:qurylys:invalid-label", errors: [{ field_name: "customer", line_key: "", code: "evidence-page" }] } }
      : base(call);
    await show(workspaceEl(), locale);
    await fill(unit("customer|"), "SYNTHETIC PARTY");
    await act(async () => unit("customer|").focus());
    await click(host.querySelector("#mock-pick"));
    await click(byText("button", copy.saveDraft));
    await fill(unit("customer|"), "SYNTHETIC EDITED PARTY");
    await fill(host.querySelector('[name="comment-customer"]')!, "SYNTHETIC COMMENT");
    expect(unit("customer|").getAttribute("aria-invalid")).toBe("true");
    expect(host.textContent).toContain(copy.errEvidencePage);
    await click(byText("button", copy.evidenceClear));
    expect(unit("customer|").getAttribute("aria-invalid")).toBe("false");
    expect(host.textContent).not.toContain(copy.errEvidencePage);
    expect(labelPosts()).toHaveLength(1);
  });
});

describe("annotation unsaved navigation", () => {
  it.each(["ru", "kk"] as const)("retains a workspace draft when SPA history departure is denied (%s)", async (locale) => {
    const navigation = new EventTarget();
    vi.stubGlobal("navigation", navigation);
    const traverse = () => {
      const event = new Event("navigate", { cancelable: true });
      Object.assign(event, { navigationType: "traverse", destination: { url: new URL("/projects", location.href).href, sameDocument: true } });
      navigation.dispatchEvent(event);
      return event.defaultPrevented;
    };
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    expect(traverse()).toBe(false);
    await fill(unit("customer|"), "SYNTHETIC HISTORY DRAFT");
    expect(traverse()).toBe(true);
    expect(confirm).toHaveBeenCalledExactlyOnceWith(annotationCopy(locale).leaveUnsaved);
    expect(unit("customer|").value).toBe("SYNTHETIC HISTORY DRAFT");
    expect(labelPosts()).toHaveLength(0);
    await click(byText("button", annotationCopy(locale).saveDraft));
    expect(traverse()).toBe(false);
    expect(confirm).toHaveBeenCalledOnce();
    expect(labelPosts()).toHaveLength(1);
  });

  function unloading() {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  }
  it.each(["ru", "kk"] as const)("protects local values until successful save (%s)", async (locale) => {
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    expect(unloading()).toBe(false);
    await fill(unit("customer|"), "SYNTHETIC UNSAVED PARTY");
    expect(unloading()).toBe(true);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const back = host.querySelector<HTMLAnchorElement>('a[href="/research/annotation/t1"]')!;
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    back.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    expect(confirm).toHaveBeenCalledWith(locale === "ru"
      ? "Есть несохранённые изменения разметки. Покинуть страницу и потерять их?"
      : "Белгілеуде сақталмаған өзгерістер бар. Беттен шығып, оларды жоғалтасыз ба?");
    await click(byText("button", annotationCopy(locale).saveDraft));
    expect(unloading()).toBe(false);
    await fill(unit("customer|"), "SYNTHETIC NEW PARTY");
    expect(unloading()).toBe(true);
    await fill(unit("customer|"), "SYNTHETIC UNSAVED PARTY");
    expect(unloading()).toBe(false);
  });
  it.each(["ru", "kk"] as const)("protects failed writes, metadata and new BoQ rows, and cleans up on unmount (%s)", async (locale) => {
    formRoute(boqForm());
    const base = router;
    router = (call) => call.method === "POST" ? { status: 503, body: { title: "Unavailable", status: 503 } } : base(call);
    await show(workspaceEl(), locale);
    expect(unloading()).toBe(false);
    await click(byText("button", annotationCopy(locale).addLine));
    expect(unloading()).toBe(true);
    await click(byText("button", annotationCopy(locale).saveDraft));
    expect(labelPosts()).toHaveLength(1);
    expect(unloading()).toBe(true);
    await show(createElement("div", null, "left"), locale);
    expect(unloading()).toBe(false);
    client.removeQueries({ queryKey: ["annotation-form"] });
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    await fill(host.querySelector('[name="comment-customer"]')!, "SYNTHETIC NOTE");
    expect(unloading()).toBe(true);
    await fill(host.querySelector('[name="comment-customer"]')!, "");
    expect(unloading()).toBe(false);
    await act(async () => unit("customer|").focus());
    await click(host.querySelector("#mock-pick"));
    expect(unloading()).toBe(true);
  });
  it.each(["ru", "kk"] as const)("does not warn for PDF navigation, same-page anchors or new tabs (%s)", async (locale) => {
    formRoute(contractForm());
    await show(workspaceEl(), locale);
    await act(async () => unit("customer|").focus());
    expect(unloading()).toBe(false);
    await fill(unit("customer|"), "SYNTHETIC PARTY");
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const probe = document.createElement("a");
    probe.href = "#local-section";
    host.append(probe);
    const send = (init: MouseEventInit = {}) => {
      // Stop the synthetic click before jsdom attempts actual navigation.
      const observed = vi.fn((event: Event) => event.preventDefault());
      probe.addEventListener("click", observed, { once: true });
      probe.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ...init }));
      expect(observed).toHaveBeenCalledOnce();
    };
    send();
    probe.href = "/research/annotation/t1";
    probe.target = "_blank";
    send();
    probe.target = "";
    send({ ctrlKey: true });
    await click(host.querySelector("#mock-page-two"));
    expect(confirm).not.toHaveBeenCalled();
    expect(unloading()).toBe(true);
  });
  it.each(["ru", "kk"] as const)("clears protection after acknowledged POST even when refresh fails (%s)", async (locale) => {
    formRoute(contractForm());
    const base = router;
    let saved = false;
    router = (call) => {
      if (call.method === "POST") saved = true;
      if (saved && FORM_URL.test(call.url)) return { status: 503, body: { title: "Unavailable", status: 503 } };
      return base(call);
    };
    await show(workspaceEl(), locale);
    await fill(unit("customer|"), "SYNTHETIC PARTY");
    expect(unloading()).toBe(true);
    await click(byText("button", annotationCopy(locale).saveDraft));
    expect(host.textContent).toContain(annotationCopy(locale).formRefreshFailed);
    expect(unloading()).toBe(false);
    await fill(unit("customer|"), "SYNTHETIC UNSAVED CHANGE");
    expect(unloading()).toBe(true);
  });
});
