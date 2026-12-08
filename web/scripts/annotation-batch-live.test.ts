/** Actual synthetic BFF/API proof of the 2000-label bound and partial retries. */
import { readFileSync } from "node:fs";
import { expect, it, vi } from "vitest";
import { annotationApi, saveLabelBatches } from "../src/lib/api/annotation";
import type { LabelsSubmit } from "../src/lib/api/annotation-types";

const state = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
const nativeFetch = globalThis.fetch;

it("saves 286 synthetic rows after partial failure without duplicate draft heads", async () => {
  const project = await nativeFetch(`${base}/api/v1/projects/${state.project_id}`);
  expect(project.status).toBe(200);
  expect((await project.json()).name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const posts: { size: number; submit: boolean; saved?: number; status: number }[] = [];
  vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
    const path = String(input);
    if (!path.startsWith("/api/v1/eval/tasks")) throw new Error("Unexpected endpoint");
    const response = await nativeFetch(`${base}${path}`, { ...init, headers: { ...Object.fromEntries(new Headers(init?.headers)), Origin: base } });
    if (init?.method === "POST" && path.endsWith("/labels")) {
      const body = JSON.parse(String(init.body));
      const result = await response.clone().json();
      posts.push({ size: body.labels.length, submit: body.submit, saved: result.saved?.length, status: response.status });
    }
    return response;
  });
  try {
    const task = await annotationApi.createTask({ name: "Synthetic batch save acceptance", project_id: state.project_id, document_ids: [state.boq_document_id], schema: "boq_v1", mode: "blind", guideline_version: "ag-1", annotators_required: 1, boq_sample_pages: 1 });
    const annotator = "Synthetic-Batch-Tester";
    await annotationApi.assign(task.id, { document_id: state.boq_document_id, annotator, role: "A" });
    const before = await annotationApi.form(task.id, state.boq_document_id, annotator, "A");
    expect(before.system).toBeNull();
    const page = before.sampled_pages![0];
    const body: LabelsSubmit = { annotator, role: "A", submit: true, labels: Array.from({ length: 286 }, (_, row) => before.fields.map((field) => ({
      field_name: field.name, line_key: `p${page}:r${row + 1}`, flag: "value" as const,
      raw_value: field.name === "row_kind" ? "item" : field.name === "description" ? "Synthetic batch item" : field.name === "unit" ? "м" : "1",
    }))).flat() };
    expect(body.labels).toHaveLength(2002);
    // Demonstrate the old single-request failure, before persisting anything.
    await expect(annotationApi.saveLabels(task.id, state.boq_document_id, body)).rejects.toMatchObject({ status: 422 });
    expect((await annotationApi.form(task.id, state.boq_document_id, annotator, "A")).labels).toHaveLength(0);
    body.labels.at(-1)!.raw_value = "SYNTHETIC INVALID AMOUNT";
    let acknowledged = 0;
    await expect(saveLabelBatches(task.id, state.boq_document_id, body, (labels) => { acknowledged += labels.length; })).rejects.toMatchObject({ status: 422 });
    expect(acknowledged).toBe(2000);
    const partial = await annotationApi.form(task.id, state.boq_document_id, annotator, "A");
    expect(partial.labels).toHaveLength(2000);
    expect(partial.submitted).toBe(false);
    body.labels.at(-1)!.raw_value = "1";
    expect((await saveLabelBatches(task.id, state.boq_document_id, body, () => undefined)).submitted).toBe(true);
    const final = await annotationApi.form(task.id, state.boq_document_id, annotator, "A");
    expect(final.labels).toHaveLength(2002);
    expect(final.labels.every((label) => label.submitted)).toBe(true);
    expect(final.system).toBeNull();
    expect(posts).toEqual([
      { size: 2002, submit: true, saved: undefined, status: 422 },
      { size: 2000, submit: false, saved: 2000, status: 201 },
      { size: 2, submit: true, saved: undefined, status: 422 },
      { size: 2000, submit: false, saved: 0, status: 201 },
      { size: 2, submit: true, saved: 2002, status: 201 },
    ]);
    console.log(JSON.stringify({ task_id: task.id, latest_units: final.labels.length, appended_synthetic_labels: 4002, score_calls: 0, posts }));
  } finally { vi.unstubAllGlobals(); }
}, 30000);
