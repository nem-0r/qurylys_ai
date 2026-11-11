/** Local-only acceptance fixture. Appends synthetic projects/labels; never touches corpus tasks. */
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
const url = new URL(base);
assert.ok(url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname));
assert.ok(!["8000", "8001"].includes(url.port));
async function request(path, body, expected = 200) {
  const response = await fetch(`${base}/api/v1${path}`, body === undefined ? {} : { method: "POST", headers: { Origin: base, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  assert.equal(response.status, expected, path);
  return response.json();
}
const project = await request("/projects", { name: `Synthetic annotation acceptance ${new Date().toISOString()}`, allow_hosted_llm: false }, 201);
const payload = new FormData();
payload.append("file", new Blob([await readFile(new URL("../../datasets/synthetic/contract_ru.pdf", import.meta.url))], { type: "application/pdf" }), "contract_ru.pdf");
payload.append("doc_type", "contract");
const upload = await fetch(`${base}/api/v1/projects/${project.id}/documents`, { method: "POST", headers: { Origin: base, "Idempotency-Key": crypto.randomUUID() }, body: payload });
assert.equal(upload.status, 202);
const accepted = await upload.json();
let job;
for (let attempt = 0; attempt < 60; attempt++) {
  job = await request(`/jobs/${accepted.job_id}`);
  if (["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(job.status)) break;
  await new Promise((resolve) => setTimeout(resolve, 1000));
}
assert.equal(job.status, "COMPLETED");
const values = { contract_number: "15/СМР-2025", contract_date: "15.03.2025", customer: "ТОО «Демо Строй»", contractor: "АО «Тест Монтаж»", total_amount: "1 250 000,00", currency: "KZT", completion_deadline: "31.12.2025" };
const tasks = [];
for (const locale of ["ru", "kk"]) {
  const task = await request("/eval/tasks", { name: `Synthetic evidence acceptance ${locale}`, project_id: project.id, document_ids: [accepted.document_id], schema: "contract_v1", mode: "blind", guideline_version: "ag-1" }, 201);
  const path = `/eval/tasks/${task.id}`;
  for (const role of ["A", "B"]) {
    const annotator = `Synthetic-${role}`;
    await request(`${path}/assignments`, { document_id: accepted.document_id, annotator, role }, 201);
    const form = await request(`${path}/documents/${accepted.document_id}/form?annotator=${annotator}&role=${role}`);
    assert.equal(form.system, null);
    assert.equal(form.labels.length, 0);
    const incomplete = await request(`${path}/documents/${accepted.document_id}/labels`, { annotator, role, labels: [], submit: true }, 422);
    assert.equal(incomplete.missing.length, 7);
    const labels = Object.entries(values).map(([field_name, raw_value]) => ({ field_name, raw_value: field_name === "contract_number" && role === "B" ? "SYNTHETIC-B" : raw_value, flag: "value", evidence: { page_no: 1, bbox: role === "A" ? [10, 20, 100, 40] : [20, 50, 140, 70], text: `Synthetic ${role} evidence fixture` } }));
    const saved = await request(`${path}/documents/${accepted.document_id}/labels`, { annotator, role, labels, submit: true }, 201);
    assert.equal(saved.submitted, true);
  }
  const disputes = await request(`${path}/disputes`);
  assert.equal(disputes.length, 1);
  tasks.push({ locale, task_id: task.id, dispute: disputes[0] });
}
await writeFile(new URL("../.smoke/annotation-synthetic-state.json", import.meta.url), JSON.stringify({ project_id: project.id, document_id: accepted.document_id, tasks }, null, 2));
console.log("PASS local synthetic project/upload/rule job, 2 blind tasks, A/B submissions, four real 422 responses, two disputes; state .smoke/annotation-synthetic-state.json");
