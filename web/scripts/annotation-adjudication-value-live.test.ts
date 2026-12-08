// @vitest-environment jsdom
/** Actual synthetic-only BFF/API 422; source DOM, no PDF rendering. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { DisputeCard } from "../src/components/annotation-disputes";
import { LocalePreview } from "../src/components/i18n-provider";
import { annotationCopy } from "../src/lib/annotation-copy";
import type { LabelsSaved } from "../src/lib/api/annotation-types";
const state = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;
async function request(path: string, body?: unknown) {
  const response = await nativeFetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(body === undefined ? 200 : 201); return response.json();
}
it.each(["ru", "kk"] as const)("recovers actual adjudication 422 (%s)", async (locale) => {
  expect((await request(`/projects/${state.project_id}`)).name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic adjudication value recovery ${locale}`, project_id: state.project_id, document_ids: [state.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1", annotators_required: 1 });
  const path = `/eval/tasks/${task.id}`, annotator = "Synthetic-value-A";
  await request(`${path}/assignments`, { document_id: state.document_id, annotator, role: "A" });
  const fields = ["contract_number", "contract_date", "customer", "contractor", "total_amount", "currency", "completion_deadline"];
  const saved: LabelsSaved = await request(`${path}/documents/${state.document_id}/labels`, { annotator, role: "A", submit: true, labels: fields.map((field_name) => ({ field_name, flag: field_name === "contract_date" ? "value" : "not_present", raw_value: field_name === "contract_date" ? "2024-02-29" : null })) });
  const label = saved.saved.find((l) => l.field_name === "contract_date")!;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let posts = 0;
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    expect(String(input)).toBe(`/api/v1${path}/adjudications`); expect(init?.method).toBe("POST"); posts++;
    const response = await nativeFetch(`${base}${String(input)}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    expect(response.status).toBe(422); expect((await response.clone().json()).errors[0].code).toBe("invalid-date"); return response;
  });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host), client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }), copy = annotationCopy(locale);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(DisputeCard, { taskId: task.id, dispute: { unit: { document_id: state.document_id, field_name: "contract_date", line_key: "" }, a: label, b: null }, filename: "synthetic.pdf", adjudicator: "Synthetic value arbiter" })))));
    const raw = host.querySelector<HTMLInputElement>('[name="raw"]')!, rationale = host.querySelector<HTMLTextAreaElement>('[name="rationale"]')!;
    await act(async () => {
      for (const [input, value] of [[raw, "31.13.2025"], [rationale, "Synthetic error recovery check"]] as const) {
        Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value")!.set!.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
    const submit = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === copy.adjudicate)!;
    await act(async () => { submit.focus(); submit.click(); });
    for (let n = 0; n < 100 && raw.getAttribute("aria-invalid") !== "true"; n++) await act(async () => new Promise<void>((resolve) => setTimeout(resolve, 25)));
    expect(posts).toBe(1); expect(document.activeElement).toBe(raw);
    expect(document.getElementById(raw.getAttribute("aria-describedby")!)?.textContent).toBe(copy.errInvalid_date);
    expect(raw.value).toBe("31.13.2025"); expect(rationale.value).toBe("Synthetic error recovery check");
    const form = await request(`${path}/documents/${state.document_id}/form?annotator=${annotator}&role=A`);
    expect(form.labels.map((l: { id: string }) => l.id).sort()).toEqual(saved.saved.map((l) => l.id).sort());
    expect(await request(`${path}/scores`)).toEqual([]);
  } finally { await act(async () => root.unmount()); client.clear(); host.remove(); vi.unstubAllGlobals(); }
});
