// @vitest-environment jsdom
/** Explicit synthetic-only BFF/DOM acceptance, prepared by annotation-synthetic-setup.mjs. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationDisputes, DisputeCard } from "../src/components/annotation-disputes";
import { LocalePreview } from "../src/components/i18n-provider";
import type { Dispute, TaskDetail } from "../src/lib/api/annotation-types";
import { annotationCopy } from "../src/lib/annotation-copy";
const state: { tasks: { locale: "ru" | "kk"; task_id: string; dispute: Dispute }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
it.each(["ru", "kk"] as const)("isolates cached dispute drafts using real BFF task data in %s", async (locale) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const tasks: TaskDetail[] = [];
  for (const fixture of state.tasks) {
    const response = await nativeFetch(`${base}/api/v1/eval/tasks/${fixture.task_id}`);
    expect(response.status).toBe(200);
    tasks.push(await response.json());
    const disputes = await nativeFetch(`${base}/api/v1/eval/tasks/${fixture.task_id}/disputes`);
    expect(disputes.status).toBe(200);
    const rows: Dispute[] = await disputes.json();
    expect(rows).toHaveLength(1);
    client.setQueryData(["annotation-disputes", fixture.task_id], rows);
  }
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const render = (task: TaskDetail) => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationDisputes, { task }))));
  try {
    await act(async () => render(tasks[0]));
    const copy = annotationCopy(locale);
    const takeB = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === copy.takeB)!;
    await act(async () => takeB.click());
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(rationale, "Synthetic previous task rationale");
      rationale.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => render(tasks[1]));
    expect(host.querySelector<HTMLInputElement>('input[name="raw"]')!.value).toBe("");
    expect(host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!.value).toBe("");
    expect(host.querySelector(".ann-dispute [role=status]")?.textContent).toContain(copy.evidenceNone);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
it.each(state.tasks)("fences pending adjudication and persists chosen B evidence via local BFF in $locale", async ({ locale, task_id, dispute }) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let written: { evidence: unknown; raw_value: string; role: string } | undefined;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let posts = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path.startsWith(`/api/v1/eval/tasks/${task_id}/`)).toBe(true);
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    if (init?.method === "POST") {
      posts++;
      expect(response.status).toBe(201);
      written = await response.clone().json();
      await gate; // Hold the real response to exercise pending UI deterministically.
    }
    return response;
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  try {
    const render = (adjudicator: string) => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(DisputeCard, { taskId: task_id, dispute, filename: "contract_ru.pdf (synthetic)", adjudicator }))));
    await act(async () => render("Synthetic-Arbiter"));
    const button = (text: string) => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === text)!;
    const takeB = button(locale === "ru" ? "Взять значение B" : "B мәнін алу");
    takeB.focus();
    await act(async () => takeB.click());
    expect(document.activeElement).toBe(takeB);
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(rationale, "Synthetic transport regression: chosen B evidence");
      rationale.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const submit = button(locale === "ru" ? "Вынести решение" : "Шешім шығару");
    submit.focus();
    await act(async () => submit.click());
    for (let attempt = 0; attempt < 100 && !written; attempt++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(written).toBeDefined();
    expect([...host.querySelectorAll("input, select, textarea, button")].every((el) => el.matches(":disabled"))).toBe(true);
    await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    await act(async () => render("Next synthetic arbiter"));
    await act(async () => { release(); await gate; });
    for (let attempt = 0; attempt < 100 && !host.textContent?.includes(annotationCopy(locale).adjudicationSaved); attempt++) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    expect(submit.matches(":disabled")).toBe(true);
    expect(posts).toBe(1);
    expect(localStorage.getItem("qurylys-adjudicator-name")).toBe("Synthetic-Arbiter");
    expect(written?.raw_value).toBe(dispute.b!.raw_value);
    expect(written?.evidence).toEqual(dispute.b!.evidence);
    expect(written?.evidence).not.toEqual(dispute.a!.evidence);
    expect(written?.role).toBe("adjudicator");
    const remaining = await nativeFetch(`${base}/api/v1/eval/tasks/${task_id}/disputes`);
    expect(remaining.status).toBe(200);
    expect(await remaining.json()).toEqual([]);
  } finally {
    release();
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
