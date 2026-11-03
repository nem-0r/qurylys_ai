// Run against an existing backend: API_URL=http://localhost:8001 node scripts/smoke-api.mjs
// Creates a synthetic project/document. No worker required; QUEUED is a valid result.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const base = `${(process.env.API_URL ?? "http://localhost:8001").replace(/\/$/, "")}/api/v1`;
const projectResponse = await fetch(`${base}/projects`, {
  method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ name: "W1-12 API smoke", allow_hosted_llm: false }),
});
assert.equal(projectResponse.status, 201);
const project = await projectResponse.json();
const body = new FormData();
body.append("file", new Blob([await readFile(new URL("../../datasets/synthetic/contract_ru.pdf", import.meta.url))], { type: "application/pdf" }), "contract_ru.pdf");
body.append("doc_type", "contract");
const uploadURL = `${base}/projects/${project.id}/documents`;
const headers = { "Idempotency-Key": crypto.randomUUID() };
const response = await fetch(uploadURL, { method: "POST", headers, body });
assert.equal(response.status, 202);
const accepted = await response.json();
assert.equal(accepted.job.id, accepted.job_id);
const replay = await fetch(uploadURL, { method: "POST", headers, body });
assert.equal(replay.status, 202);
assert.equal((await replay.json()).document_id, accepted.document_id);
const duplicate = await fetch(uploadURL, { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body });
assert.equal(duplicate.status, 409);
assert.match(duplicate.headers.get("content-type"), /application\/problem\+json/);
assert.equal((await duplicate.json()).existing_id, accepted.document_id);
const jobResponse = await fetch(`${base}/jobs/${accepted.job_id}`);
assert.equal(jobResponse.status, 200);
const job = await jobResponse.json();
assert.ok(["PENDING", "QUEUED", "PROCESSING", "COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED", "RETRYING"].includes(job.status));
const pdf = await fetch(`${base}/documents/${accepted.document_id}/file`);
assert.equal(pdf.status, 200);
assert.match(pdf.headers.get("content-type"), /application\/pdf/);
const bytes = new Uint8Array(await pdf.arrayBuffer());
assert.equal(new TextDecoder().decode(bytes.slice(0, 5)), "%PDF-");
console.log(JSON.stringify({ project_id: project.id, ...accepted, current_status: job.status, checks: "201 create, 202 upload/replay, 409 duplicate, 200 job/PDF" }, null, 2));
