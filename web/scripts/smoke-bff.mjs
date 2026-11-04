/** Real Next HTTP -> real backend smoke; synthetic PDF only, no explicit model calls. */
import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
const base = process.env.WEB_SMOKE_URL || "http://localhost:3101";
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(base).hostname), "Use the local Next server only");
const checks = [];
async function call(path, init) {
  const response = await fetch(`${base}/api/v1${path}`, { ...init, redirect: "manual" });
  assert.ok(response.ok, `${path}: ${response.status} ${await (response.ok ? Promise.resolve("") : response.text())}`);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.ok(response.headers.get("x-request-id"));
  return response;
}
const denied = await fetch(`${base}/api/v1/projects`, { method: "POST", headers: { origin: "https://untrusted.invalid", "content-type": "application/json" }, body: "{}" });
assert.equal(denied.status, 403); checks.push("cross-origin write rejected before backend");
const projectResponse = await call("/projects", { method: "POST", headers: { origin: new URL(base).origin, "content-type": "application/json" }, body: JSON.stringify({ name: "BFF web smoke (synthetic)", description: "Local Next proxy smoke; synthetic fixture only", allow_hosted_llm: false }) });
const project = await projectResponse.json(); checks.push(`project created (${projectResponse.status})`);
const bytes = await readFile(new URL("../public/demo-contract.pdf", import.meta.url));
const body = new FormData(); body.append("file", new File([bytes], "synthetic-bff-smoke.pdf", { type: "application/pdf" })); body.append("doc_type", "contract");
const init = { method: "POST", body, headers: { "idempotency-key": randomUUID() } };
const uploadResponse = await call(`/projects/${project.id}/documents`, init);
assert.equal(uploadResponse.status, 202); const uploaded = await uploadResponse.json();
checks.push("multipart PDF upload accepted (202)");
const replay = await (await call(`/projects/${project.id}/documents`, init)).json();
assert.equal(replay.document_id, uploaded.document_id); assert.equal(replay.job_id, uploaded.job_id); checks.push("upload retry retained document/job IDs");
const original = await call(`/documents/${uploaded.document_id}/file`);
assert.equal(original.headers.get("content-type"), "application/pdf");
assert.equal(original.headers.get("accept-ranges"), "bytes"); assert.ok(original.headers.get("etag"));
const sha = (value) => createHash("sha256").update(value).digest("hex");
assert.equal(sha(Buffer.from(await original.arrayBuffer())), sha(bytes)); checks.push("byte-identical full PDF with ETag/Accept-Ranges");
const range = await call(`/documents/${uploaded.document_id}/file`, { headers: { range: "bytes=0-31", "if-range": original.headers.get("etag") } });
assert.equal(range.status, 206); assert.equal(range.headers.get("content-range"), `bytes 0-31/${bytes.length}`); assert.equal(range.headers.get("content-length"), "32");
assert.deepEqual(Buffer.from(await range.arrayBuffer()), bytes.subarray(0, 32)); checks.push("206 Range/If-Range retained exact 32 bytes and metadata");
const conditional = await fetch(`${base}/api/v1/documents/${uploaded.document_id}/file`, { headers: { "if-none-match": original.headers.get("etag") } });
// The backend's current FileResponse may ignore If-None-Match; report its actual behavior.
assert.ok([200, 304].includes(conditional.status)); await conditional.arrayBuffer();
const invalid = await fetch(`${base}/api/v1/projects`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ name: "" }) });
assert.equal(invalid.status, 422); assert.equal(invalid.headers.get("content-type"), "application/problem+json"); checks.push("422 problem response retained");
await call("/research/experiments?limit=1"); checks.push("research GET through same-origin BFF");
const evidence = { checked_at: new Date().toISOString(), next_origin: base, backend: "localhost:8001 (configured in Next server)", project_id: project.id, document_id: uploaded.document_id, job_id: uploaded.job_id, sha256: sha(bytes), conditional_status: conditional.status, checks, limits: "Real HTTP transport only; no browser interactions, worker completion or model output asserted." };
await mkdir(new URL("../.smoke/", import.meta.url), { recursive: true });
await writeFile(new URL("../.smoke/bff-api-smoke.json", import.meta.url), JSON.stringify(evidence, null, 2));
console.log(JSON.stringify(evidence, null, 2));
