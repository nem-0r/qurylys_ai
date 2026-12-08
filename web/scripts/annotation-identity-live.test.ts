// @vitest-environment jsdom
/** Existing synthetic data only. Real BFF GETs; PDF paint is simulated. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { AnnotationWorkspace } from "../src/components/annotation-workspace";
import { LocalePreview } from "../src/components/i18n-provider";
import type { AnnotationForm, TaskDetail } from "../src/lib/api/annotation-types";

vi.mock("../src/components/pdf-viewer", () => ({ PdfViewer: ({ fileUrl, sourceBbox }: { fileUrl: string; sourceBbox?: number[] }) => createElement("div", { "data-pdf-url": fileUrl, "data-pdf-bbox": JSON.stringify(sourceBbox) }) }));
const state: { project_id: string; document_id: string; tasks: { task_id: string }[] } = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;

it.each(["ru", "kk"] as const)("switches cached synthetic annotator roles with the original PDF through BFF (%s)", async (locale) => {
  const response = await nativeFetch(`${base}/api/v1/eval/tasks/${state.tasks[0].task_id}`);
  expect(response.status).toBe(200);
  const task: TaskDetail = await response.json();
  expect(task.name.startsWith("Synthetic ")).toBe(true);
  expect(task.project_id).toBe(state.project_id);
  const doc = task.documents.find((doc) => doc.document_id === state.document_id)!;
  const assignments = ["A", "B"].map((role) => doc.assignments.find((assignment) => assignment.role === role)!);
  expect(assignments.every((assignment) => assignment.annotator.startsWith("Synthetic"))).toBe(true);
  const forms: AnnotationForm[] = [];
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  for (const assignment of assignments) {
    const response = await nativeFetch(`${base}/api/v1/eval/tasks/${task.id}/documents/${doc.document_id}/form?annotator=${encodeURIComponent(assignment.annotator)}&role=${assignment.role}`);
    expect(response.status).toBe(200);
    const form: AnnotationForm = await response.json();
    expect(form.mode).toBe("blind");
    expect(form.system).toBeNull();
    expect(form.submitted).toBe(true);
    forms.push(form);
    client.setQueryData(["annotation-form", task.id, doc.document_id, assignment.annotator, assignment.role], form);
  }
  expect(forms[0].labels.find((label) => label.field_name === "contract_number")!.raw_value).not.toBe(forms[1].labels.find((label) => label.field_name === "contract_number")!.raw_value);
  const created: string[] = [], revoked: string[] = [], reads: string[] = [];
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    expect(init?.method ?? "GET").toBe("GET");
    expect([`/api/v1/documents/${doc.document_id}`, `/api/v1/documents/${doc.document_id}/file`]).toContain(path);
    reads.push(path);
    return nativeFetch(`${base}${path}`, init);
  });
  const oldCreate = Object.getOwnPropertyDescriptor(URL, "createObjectURL");
  const oldRevoke = Object.getOwnPropertyDescriptor(URL, "revokeObjectURL");
  Object.defineProperty(URL, "createObjectURL", { configurable: true, value: (blob: Blob) => {
    expect(blob.size).toBeGreaterThan(0);
    const value = `blob:synthetic-${created.length}`; created.push(value); return value;
  } });
  Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: (url: string) => revoked.push(url) });
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  const settle = () => act(async () => { return new Promise<void>((resolve) => setTimeout(resolve, 25)); });
  try {
    for (const index of [0, 1, 0]) {
      const assignment = assignments[index];
      await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, createElement(AnnotationWorkspace, { taskId: task.id, documentId: doc.document_id, annotator: assignment.annotator, role: assignment.role })))));
      for (let i = 0; i < 100 && !host.querySelector("[data-pdf-url]"); i++) await settle();
      const field = host.querySelector<HTMLInputElement>('[data-unit="contract_number|"]')!;
      expect(field.value).toBe(forms[index].labels.find((label) => label.field_name === "contract_number")!.raw_value);
      expect(field.matches(":disabled")).toBe(true);
      expect(host.querySelector("[data-pdf-bbox]")).toBeNull();
      expect(host.querySelector("[data-pdf-url]")?.getAttribute("data-pdf-url")).toBe(created[0]);
    }
    expect(created).toHaveLength(1);
    expect(reads.filter((path) => path.endsWith("/file"))).toHaveLength(1);
    expect(revoked).toEqual([]);
  } finally {
    await act(async () => root.unmount()); client.clear(); host.remove();
    if (oldCreate) Object.defineProperty(URL, "createObjectURL", oldCreate); else Reflect.deleteProperty(URL, "createObjectURL");
    if (oldRevoke) Object.defineProperty(URL, "revokeObjectURL", oldRevoke); else Reflect.deleteProperty(URL, "revokeObjectURL");
    vi.unstubAllGlobals();
  }
  expect(revoked).toEqual(created);
});
