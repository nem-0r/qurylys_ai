// @vitest-environment jsdom
/** Real local BFF rejection; source DOM localization, not compiled browser acceptance. */
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { AnnotationProblem } from "../src/components/annotation-problem";
import { LocalePreview } from "../src/components/i18n-provider";
import { ApiError, type Problem } from "../src/lib/api/client";
import { annotationCopy } from "../src/lib/annotation-copy";
const state = JSON.parse(readFileSync(".smoke/annotation-synthetic-state.json", "utf8"));
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
if (target.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(target.hostname) || ["8000", "8001"].includes(target.port)) throw new Error("Local BFF required");
async function request(path: string, body?: unknown, status = body === undefined ? 200 : 201) {
  const response = await fetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  expect(response.status).toBe(status);
  return response.json();
}
it.each(["ru", "kk"] as const)("localizes actual evidence-page rejection without appending labels (%s)", async (locale) => {
  const project = await request(`/projects/${state.project_id}`);
  expect(project.name.startsWith("Synthetic annotation acceptance ")).toBe(true);
  const task = await request("/eval/tasks", { name: `Synthetic error localization ${locale}`, project_id: state.project_id, document_ids: [state.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" });
  const annotator = "Synthetic-Error-Localization";
  await request(`/eval/tasks/${task.id}/assignments`, { document_id: state.document_id, annotator, role: "A" });
  const path = `/eval/tasks/${task.id}/documents/${state.document_id}`;
  const problem: Problem = await request(`${path}/labels`, { annotator, role: "A", submit: false, labels: [
    { field_name: "contract_number", line_key: "", flag: "value", raw_value: "SYNTHETIC-42", evidence: { page_no: 9999 } },
  ] }, 422);
  expect(problem.errors).toMatchObject([{ field_name: "contract_number", code: "evidence-page" }]);
  const form = await request(`${path}/form?annotator=${annotator}&role=A`);
  expect(form.labels).toEqual([]);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div"); document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(AnnotationProblem, { error: new ApiError(422, problem) }))));
    expect(host.querySelector('[role="alert"]')?.textContent).toContain(annotationCopy(locale).errEvidencePage);
    expect(host.textContent).not.toContain(problem.detail);
    expect(host.textContent).not.toContain("evidence page");
  } finally {
    await act(async () => root.unmount()); host.remove(); vi.unstubAllGlobals();
  }
});
