/** Local synthetic BoQ fixture; native Node multipart transport, no models. */
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const target = new URL(base);
assert.ok(target.protocol === "http:" && ["localhost", "127.0.0.1"].includes(target.hostname));
assert.ok(!["8000", "8001"].includes(target.port));
const statePath = new URL("../.smoke/annotation-synthetic-state.json", import.meta.url);
const state = JSON.parse(await readFile(statePath, "utf8"));
async function get(path) {
  const response = await fetch(`${base}/api/v1${path}`);
  assert.equal(response.status, 200);
  return response.json();
}
const project = await get(`/projects/${state.project_id}`);
assert.ok(project.name.startsWith("Synthetic annotation acceptance "));
const payload = new FormData();
payload.append("file", new Blob([await readFile(new URL("../../datasets/synthetic/boq_ru_grid.pdf", import.meta.url))], { type: "application/pdf" }), "boq_ru_grid.pdf");
payload.append("doc_type", "boq");
const response = await fetch(`${base}/api/v1/projects/${state.project_id}/documents`, { method: "POST", headers: { Origin: base, "Idempotency-Key": crypto.randomUUID() }, body: payload });
assert.equal(response.status, 202);
const uploaded = await response.json();
let job;
for (let attempt = 0; attempt < 60; attempt++) {
  job = await get(`/jobs/${uploaded.job_id}`);
  if (["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(job.status)) break;
  await new Promise((resolve) => setTimeout(resolve, 1000));
}
assert.equal(job.status, "COMPLETED");
await writeFile(statePath, JSON.stringify({ ...state, boq_document_id: uploaded.document_id }, null, 2));
console.log("PASS synthetic BoQ uploaded/rule job completed; fixture state updated; no model calls");
