/** Explicit degraded verification. Real BFF/API/worker; PDF.js pixels and navigation are stubbed. */
import { act, createElement, useEffect, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createHash, randomUUID } from "node:crypto";
import axe from "axe-core";
import { expect, it, vi } from "vitest";
import { localStack } from "../e2e/local-stack.mjs";
import { Providers } from "../src/components/providers";
import { Shell } from "../src/components/shell";
import { ProjectsPage } from "../src/components/projects-page";
import { ProjectWorkspace } from "../src/components/project-workspace";
import { AnalyzerPage } from "../src/components/analyzer-page";
import { ValidationPage } from "../src/components/validation-page";
import { AssistantPage } from "../src/components/assistant-page";
import { dictionaries, setLocale } from "../src/lib/locale-store";
import { api, USE_MOCKS } from "../src/lib/api/client";
import type { ChatAnswer } from "../src/lib/api/chat-types";
import type { Project, UploadResponse } from "../src/lib/api/types";

const state = vi.hoisted(() => ({ pathname: "/projects", documentId: "" }));
let cache: QueryClient;
function ObserveCache() {
  const client = useQueryClient();
  useEffect(() => { cache = client; }, [client]);
  return null;
}
vi.mock("next/navigation", () => ({
  usePathname: () => state.pathname,
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(state.documentId ? { document: state.documentId } : {}),
}));
vi.mock("../src/components/use-document-source", () => ({ useDocumentSource: () => ({ source: { url: "blob:synthetic-pdf-stub" }, retry: vi.fn() }) }));
vi.mock("pdfjs-dist", () => ({ GlobalWorkerOptions: {}, getDocument: () => ({
  promise: Promise.resolve({ numPages: 1, getPage: async () => ({ getViewport: ({ scale }: { scale: number }) => ({ width: 595 * scale, height: 842 * scale }), render: () => ({ promise: Promise.resolve(), cancel: vi.fn() }) }) }), destroy: vi.fn(),
}) }));

it("checks the real synthetic workflow through Next, mounted UI and five-page axe DOM audits", async () => {
  expect(USE_MOCKS).toBe(false);
  const { baseURL } = localStack();
  const nativeFetch = globalThis.fetch;
  const requests: { method: string; path: string; status: number }[] = [];
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const target = typeof input === "string" && input.startsWith("/api/") ? `${baseURL}${input}` : input;
    const response = await nativeFetch(target, init);
    requests.push({ method: init?.method ?? "GET", path: String(target).replace(baseURL, ""), status: response.status });
    return response;
  });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => { callback(0); return 1; });
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as CanvasRenderingContext2D);
  HTMLElement.prototype.scrollIntoView = vi.fn();
  document.title = "Qurylys AI · HTTP/jsdom verification";
  document.documentElement.lang = "ru";
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const evidence: Record<string, unknown> = {
    checked_at: new Date().toISOString(), frontend: baseURL, upstream: "http://localhost:8001",
    limits: "HTTP + mounted jsdom only. Next router, PDF.js/canvas/resize are stubbed. No browser pixels, real keyboard/layout or color-contrast audit. Scripted model tokens are fixture metadata, not measurements.",
  };
  const audits: unknown[] = [];
  await mkdir(".smoke/e2e-fallback", { recursive: true });
  const save = () => writeFile(".smoke/e2e-fallback/evidence.json", JSON.stringify({ ...evidence, requests, audits }, null, 2));
  const show = async (pathname: string, component: ReactElement) => {
    state.pathname = pathname;
    await act(async () => root.render(createElement(Providers, null, createElement(ObserveCache), createElement(Shell, null, component))));
  };
  const until = async (check: () => boolean, timeout = 15_000) => {
    const deadline = Date.now() + timeout;
    while (!check() && Date.now() < deadline) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 30)); });
    expect(check(), host.textContent?.slice(-1800)).toBe(true);
  };
  const button = (label: string, scope: ParentNode = host) => {
    const found = [...scope.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent?.trim() === label || item.getAttribute("aria-label") === label);
    if (!found) throw new Error(`Missing button: ${label}`);
    return found;
  };
  const audit = async (name: string) => {
    // axe cannot measure CSS/canvas geometry or contrast in jsdom. Keep all other rules active.
    let result!: axe.AxeResults;
    await act(async () => { result = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] }, rules: { "color-contrast": { enabled: false } } }); });
    audits.push({ page: name, violations: result.violations, incomplete: result.incomplete.map((rule) => rule.id), passes: result.passes.map((rule) => rule.id) });
    await writeFile(`.smoke/e2e-fallback/${name}.html`, `<!doctype html>${document.documentElement.outerHTML}`);
    await save(); expect(result.violations, name).toEqual([]);
  };
  const t = dictionaries.ru;
  const create = vi.spyOn(api, "createProject");
  try {
    await show("/projects", createElement(ProjectsPage));
    await until(() => !!host.querySelector("table") || host.textContent!.includes(t.projects.empty));
    await act(async () => button(t.projects.new).click());
    const dialog = document.querySelector('[role="dialog"]')!;
    (dialog.querySelector('[name="name"]') as HTMLInputElement).value = `E2E jsdom synthetic ${Date.now()}`;
    (dialog.querySelector('[name="description"]') as HTMLTextAreaElement).value = "Synthetic HTTP/jsdom BFF smoke; hosted calls disabled";
    await act(async () => dialog.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    await until(() => create.mock.results.length === 1 && !document.querySelector('[role="dialog"]'));
    const project = await create.mock.results[0].value as Project;
    expect(project.allow_hosted_llm).toBe(false); evidence.project_id = project.id; await save();
    await audit("projects-ru-light");
    await show(`/projects/${project.id}`, createElement(ProjectWorkspace, { id: project.id }));
    await until(() => host.textContent!.includes(project.name) && !!host.querySelector(".upload-panel"));
    const bytes = await readFile("public/demo-contract.pdf");
    const boundary = `qurylys-${randomUUID()}`;
    const body = Buffer.concat([Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="doc_type"\r\n\r\ncontract\r\n--${boundary}\r\nContent-Disposition: form-data; name="file"; filename="synthetic-e2e-jsdom.pdf"\r\nContent-Type: application/pdf\r\n\r\n`), bytes, Buffer.from(`\r\n--${boundary}--\r\n`)]);
    const response = await fetch(`${baseURL}/api/v1/projects/${project.id}/documents`, { method: "POST", body, headers: { "content-type": `multipart/form-data; boundary=${boundary}`, "idempotency-key": randomUUID() } });
    expect(response.status).toBe(202);
    const receipt = await response.json() as UploadResponse;
    evidence.receipt = receipt; await save();
    let job = await api.job(receipt.job_id);
    const deadline = Date.now() + 60_000;
    while (["PENDING", "QUEUED", "PROCESSING", "RETRYING"].includes(job.status) && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 250)); job = await api.job(receipt.job_id);
    }
    evidence.job = job; await save(); expect(job.status, JSON.stringify(job)).toBe("COMPLETED");
    await act(async () => { await cache.invalidateQueries({ queryKey: ["documents", project.id] }); });
    const original = await fetch(`${baseURL}/api/v1/documents/${receipt.document_id}/file`);
    expect(original.status).toBe(200);
    const hash = (data: Uint8Array) => createHash("sha256").update(data).digest("hex");
    expect(hash(new Uint8Array(await original.arrayBuffer()))).toBe(hash(bytes));
    await audit("workspace-ru-light");
    state.documentId = receipt.document_id;
    await show("/analyzer", createElement(AnalyzerPage));
    await until(() => !!host.querySelector(".field-card"));
    const fields = await api.fields(receipt.document_id);
    const field = fields.find((item) => item.field_name === "total_amount")!;
    expect(field.current_value).toBeTruthy(); expect(field.evidence[0].bbox).toHaveLength(4);
    const card = document.getElementById(field.id)!;
    await act(async () => button(t.analyzer.source, card).click());
    await until(() => !!host.querySelector(".pdf-highlight"));
    expect(parseFloat((host.querySelector(".pdf-highlight") as HTMLElement).style.width)).toBeGreaterThan(0);
    await act(async () => button(t.analyzer.approve, card).click());
    await until(() => [...card.querySelectorAll<HTMLButtonElement>("button")].some((item) => item.textContent?.trim() === t.analyzer.approved && item.disabled));
    const approved = (await api.fields(receipt.document_id)).find((item) => item.id === field.id)!;
    expect(approved.reviews.at(-1)?.action).toBe("approve"); expect(approved.review_seq).toBe(field.review_seq + 1);
    evidence.approved_field = { id: field.id, before: field.review_seq, after: approved.review_seq };
    await audit("analyzer-ru-light");
    await show("/validation", createElement(ValidationPage));
    await until(() => !button(t.validation.start).disabled);
    await act(async () => button(t.validation.start).click());
    await until(() => !!host.querySelector(".validation-run") && !button(t.validation.start).disabled);
    expect((await api.findings(project.id)).run?.status).toBe("completed");
    await audit("validation-ru-light");
    await show("/assistant", createElement(AssistantPage));
    await until(() => !!host.querySelector("textarea"));
    const textarea = host.querySelector("textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(textarea, "Какие замечания есть в проекте? Используй list_findings.");
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const chat = vi.spyOn(api, "chat");
    await act(async () => textarea.form!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    await until(() => !!host.querySelector(".answer-panel, .chat-failure"), 75_000);
    const outcome: { answer: ChatAnswer } | { error: string } = await Promise.resolve(chat.mock.results[0].value as Promise<ChatAnswer>).then((answer) => ({ answer }), (error: Error) => ({ error: error.message }));
    evidence.chat = outcome; await save();
    if ("answer" in outcome) {
      await act(async () => { host.querySelector("details")!.open = true; });
    }
    await audit("assistant-ru-light");
    for (const [name, pathname, component] of [
      ["assistant", "/assistant", createElement(AssistantPage)],
      ["validation", "/validation", createElement(ValidationPage)],
      ["analyzer", "/analyzer", createElement(AnalyzerPage)],
      ["workspace", `/projects/${project.id}`, createElement(ProjectWorkspace, { id: project.id })],
      ["projects", "/projects", createElement(ProjectsPage)],
    ] as const) {
      await act(async () => { document.documentElement.dataset.theme = "dark"; window.dispatchEvent(new Event("qurylys-theme")); setLocale("kk"); });
      await show(pathname, component);
      await until(() => !!host.querySelector("main h1") && !host.querySelector('main .feedback[role="status"]'));
      await audit(`${name}-kk-dark`);
    }
    // Setup failures stay failures after recording all five mounted page audits.
    expect("answer" in outcome, JSON.stringify(outcome)).toBe(true);
    if ("answer" in outcome) expect(outcome.answer.tool_trace.some((entry) => entry.tool === "list_findings" && ["ok", "empty"].includes(entry.status))).toBe(true);
    evidence.completed = true; await save();
  } finally {
    await save(); await act(async () => root.unmount()); host.remove();
    vi.restoreAllMocks(); vi.unstubAllGlobals();
  }
});
