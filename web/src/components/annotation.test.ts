// @vitest-environment jsdom
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { annotationApi } from "@/lib/api/annotation";
import type { AnnotationForm, Dispute, ScoreRun, TaskDetail } from "@/lib/api/annotation-types";
import type { Locale } from "@/lib/locale-store";
import { annotationCopy } from "@/lib/annotation-copy";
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
    PdfViewer: ({ onPick, onPageChange }: { onPick?: (p: unknown) => void; onPageChange?: (n: number) => void }) => {
      React.useEffect(() => { onPageChange?.(3); }, [onPageChange]);
      return React.createElement("div", null,
        React.createElement("button", { type: "button", id: "mock-pick", onClick: () => onPick?.({ page: 3, bbox: [10, 20, 110, 60], pageWidth: 600, pageHeight: 800 }) }, "mock-pdf"),
        React.createElement("button", { type: "button", id: "mock-page-two", onClick: () => onPageChange?.(2) }, "page-two"),
        React.createElement("button", { type: "button", id: "mock-pick-two", onClick: () => onPick?.({ page: 2, bbox: [5, 6, 50, 60], pageWidth: 600, pageHeight: 800 }) }, "pick-two"));
    },
  };
});
import { AnnotationPage } from "./annotation-page";
import { AnnotationTaskPage } from "./annotation-task";
import { AnnotationWorkspace } from "./annotation-workspace";
import { AnnotationDisputes, DisputeCard } from "./annotation-disputes";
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
  it("refuses to create without documents", async () => {
    taskRoutes();
    await show(createElement(AnnotationPage));
    await fill(document.querySelector('input[name="task-name"]')!, "X");
    await click(byText("button", "Создать задачу"));
    expect(document.body.textContent).toContain("Выберите хотя бы один документ.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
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
    const panel = document.querySelector<HTMLElement>('[role="tabpanel"]')!;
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
  it("surfaces an unnormalizable value (invalid-label) with its detail", async () => {
    formRoute(contractForm());
    const base = router;
    router = (c) => c.method === "POST" && c.url.includes("/labels")
      ? { status: 422, body: { type: "https://x/problems/invalid-label", title: "Invalid label", status: 422, detail: "contract_date: value cannot be normalised" } }
      : base(c);
    await show(workspaceEl());
    await fill(unit("contract_date|"), "вчера");
    await click(byText("button", "Сохранить черновик"));
    expect(document.body.textContent).toContain("Значение не удалось нормализовать");
    expect(document.body.textContent).toContain("contract_date: value cannot be normalised");
  });
  it("is read-only once submitted", async () => {
    formRoute(contractForm({ submitted: true }));
    await show(workspaceEl());
    expect(document.body.textContent).toContain("уже сдана");
    expect(document.querySelector("fieldset")!.disabled).toBe(true);
    expect([...document.querySelectorAll("button")].some((b) => b.textContent === "Сдать разметку")).toBe(false);
  });
});

describe("comments, per-field errors and verbatim identifiers", () => {
  const invalidLabel = (errors: unknown[]) => ({ status: 422, body: { type: "https://x/problems/invalid-label", title: "Invalid label", status: 422, detail: "contract_date: not a date", errors } });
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
    expect(document.body.textContent).toContain("Ничего не сохранено");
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
    await act(async () => document.querySelector(".ann-dispute")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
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
    await act(async () => document.querySelector(".ann-dispute")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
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
    await act(async () => document.querySelector(".ann-dispute")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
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
      disabled = [...document.querySelectorAll(".ann-dispute input, .ann-dispute select, .ann-dispute textarea, .ann-dispute button")].map((el) => el.matches(":disabled"));
      // Enter / requestSubmit can dispatch submit even when the submit button is disabled.
      await act(async () => document.querySelector(".ann-dispute")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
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
  it("shows A and B side by side and requires a rationale before anything is sent", async () => {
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
  it("formats percent, intervals and thousands, with rule before rule+llm", async () => {
    await show(createElement(ScoreView, { run: run() }));
    const groups = [...document.querySelectorAll("[data-group]")].map((g) => g.getAttribute("data-group"));
    expect(groups).toEqual(["rule", "rule+llm"]);
    const row = [...document.querySelectorAll('[data-group="rule"] tbody tr')][0];
    const cells = [...row.querySelectorAll("th,td")].map((c) => c.textContent);
    expect(cells[0]).toBe("Заказчик");
    expect(cells[1]).toBe("1 234");
    expect(cells.slice(2, 5)).toEqual(["90,9 %", "88,2 %", "89,5 %"]);
    expect(cells[5]).toBe("89,0 % – 92,5 %");
    expect(cells[11]).toBe("3 / 1 500");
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
    expect(document.querySelector("table")).toBeNull();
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
