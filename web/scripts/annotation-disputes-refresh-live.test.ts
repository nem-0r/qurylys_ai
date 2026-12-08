// @vitest-environment jsdom
/** Local BFF + DOM; synthetic labels only. Transient read faults are client-injected. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationDisputes } from "../src/components/annotation-disputes";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { Dispute, TaskDetail } from "../src/lib/api/annotation-types";
const fixture: { project_id: string; document_id: string } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(body === undefined ? 200 : 201);
  return response.json();
}
it.each(["ru", "kk"] as const)("preserves dispute draft across read failure and keeps confirmed decision locked (%s)", async (locale) => {
  const project = await request(`/projects/${fixture.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic disputes refresh ${locale}`, project_id: fixture.project_id, document_ids: [fixture.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
  for (const role of ["A", "B"]) {
    const annotator = `Synthetic-${role}`;
    await request(`/eval/tasks/${task.id}/assignments`, { document_id: fixture.document_id, annotator, role });
    const form = await request(`/eval/tasks/${task.id}/documents/${fixture.document_id}/form?annotator=${annotator}&role=${role}`);
    expect(form.system).toBeNull();
    const labels = form.fields.map((field: { name: string }) => field.name === "contract_number"
      ? { field_name: field.name, flag: "value", raw_value: `SYNTHETIC-${role}`, evidence: { page_no: 1 } }
      : { field_name: field.name, flag: "not_present" });
    await request(`/eval/tasks/${task.id}/documents/${fixture.document_id}/labels`, { annotator, role, labels, submit: true });
  }
  const detail: TaskDetail = await request(`/eval/tasks/${task.id}`);
  const rows: Dispute[] = await request(`/eval/tasks/${task.id}/disputes`);
  expect(rows).toHaveLength(1);
  localStorage.clear();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let failRead = false, posts = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(path).toBe(`/api/v1/eval/tasks/${task.id}/${init?.method === "POST" ? "adjudications" : "disputes"}`);
    if (failRead && path.endsWith("/disputes")) return Response.json({ status: 503, title: "Synthetic read interruption" }, { status: 503 });
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    expect(response.status).toBe(init?.method === "POST" ? 201 : 200);
    if (init?.method === "POST") { posts++; failRead = true; }
    return response;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["annotation-disputes", task.id], rows);
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const copy = annotationCopy(locale);
  const button = (text: string) => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === text)!;
  const fill = async (el: HTMLInputElement | HTMLTextAreaElement, value: string) => act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  const flush = () => act(async () => { return new Promise<void>((resolve) => setTimeout(resolve, 30)); });
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationDisputes, { task: detail })))));
    const name = host.querySelector<HTMLInputElement>('input[name="adjudicator"]')!;
    await act(async () => button(copy.takeB).click());
    const rationale = host.querySelector<HTMLTextAreaElement>('textarea[name="rationale"]')!;
    await fill(rationale, "Synthetic read recovery rationale");
    await act(async () => button(copy.adjudicate).click());
    expect(document.activeElement).toBe(name);
    expect(name.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(name.getAttribute("aria-describedby") ?? "")?.textContent).toBe(copy.adjudicatorRequired);
    expect(posts).toBe(0);
    expect(await request(`/eval/tasks/${task.id}/disputes`)).toEqual(rows);
    await fill(name, "Synthetic-Refresh-Arbiter");
    expect(name.getAttribute("aria-invalid")).toBe("false");
    expect(name.hasAttribute("aria-describedby")).toBe(false);
    expect(host.textContent).not.toContain(copy.adjudicatorRequired);
    expect(rationale.value).toBe("Synthetic read recovery rationale");
    expect(host.querySelector<HTMLInputElement>('input[name="raw"]')!.value).toBe(rows[0].b!.raw_value);
    rationale.focus();
    failRead = true;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", task.id] }); });
    await flush();
    expect(host.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(document.activeElement).toBe(rationale);
    expect(host.textContent).toContain(copy.disputesRefreshFailed);
    expect(button(copy.adjudicate).matches(":disabled")).toBe(true);
    await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(posts).toBe(0);
    failRead = false;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", task.id] }); });
    await flush();
    expect(rationale.value).toBe("Synthetic read recovery rationale");
    expect(button(copy.adjudicate).matches(":disabled")).toBe(false);
    await act(async () => button(copy.adjudicate).click());
    for (let attempt = 0; attempt < 100 && !host.textContent?.includes(copy.adjudicationSaved); attempt++) await flush();
    expect(host.textContent).toContain(copy.adjudicationSaved);
    expect(host.querySelector('textarea[name="rationale"]')).toBe(rationale);
    expect(rationale.matches(":disabled")).toBe(true);
    await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(posts).toBe(1);
    expect(await request(`/eval/tasks/${task.id}/disputes`)).toEqual([]);
    failRead = false;
    await act(async () => { await client.invalidateQueries({ queryKey: ["annotation-disputes", task.id] }); });
    await flush();
    expect(host.querySelector(".ann-dispute")).toBeNull();
    expect(host.textContent).toContain(copy.noDisputes);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals();
  }
});
