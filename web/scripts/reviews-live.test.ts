import { API_URL } from "./live-transport";
/** Explicit local synthetic review/checkpoint smoke; no model calls or backend edits. */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";
import { resumeReviewedSession, sessionDecision } from "../src/lib/reviews";
import { ReviewSessionSummary } from "../src/components/review-session";
import { findingSources } from "../src/lib/validation";

afterEach(() => vi.unstubAllGlobals());

it("starts, restores, rejects stale decisions, corrects a real field and finishes a persisted session", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const asgi = process.env.WEB_REVIEW_SMOKE_ASGI === "true";
  if (!asgi) {
    const schema = await (await fetch(`${API_URL}/openapi.json`)).json();
    expect(schema.components.schemas.ResumeBody.properties, "Shared HTTP API is stale: update/restart it to expose expected_field_seq").toHaveProperty("expected_field_seq");
  }
  if (asgi) {
    // Explicit verification of current backend code when the shared HTTP process is stale.
    // This is not HTTP/browser evidence for /reviews and never a production fallback.
    // A fresh Python process per request also verifies Postgres checkpoint restoration.
    const originalFetch = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: string | URL | Request, init?: RequestInit) => {
      const url = new URL(String(input), API_URL);
      if (!url.pathname.includes("/reviews") || init?.method === "OPTIONS") return originalFetch(input, init);
      const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
      const tmp = new URL("../.smoke/tmp/", import.meta.url);
      await mkdir(tmp, { recursive: true });
      const code = [
        "import sys, json, os",
        "from fastapi.testclient import TestClient",
        "from qurylys.api.main import app",
        "from qurylys.agents.model import ChatSettings",
        "assert ChatSettings().model_config_or_none() is None, 'Smoke requires no configured chat model'",
        "token = os.environ.get('QURYLYS_API_TOKEN', '')",
        "headers = {'Authorization': f'Bearer {token}'} if token else {}",
        "headers['Content-Type'] = 'application/json'",
        "with TestClient(app) as client:",
        "    response = client.request(sys.argv[1], sys.argv[2], headers=headers, content=sys.argv[3] or None)",
        "    print(json.dumps({'status': response.status_code, 'body': response.json()}))",
      ].join("\n");
      const result = await promisify(execFile)(`${backend}.venv/bin/python`, ["-B", "-c", code, init?.method ?? "GET", url.pathname, String(init?.body ?? "")], {
        cwd: backend, timeout: 30_000,
        env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", TMPDIR: fileURLToPath(tmp) },
      });
      const response = JSON.parse(result.stdout.trim().split("\n").at(-1)!);
      return Response.json(response.body, { status: response.status });
    });
  }
  const project = await api.createProject({ name: "Review session web smoke (synthetic)", description: "Synthetic fixture smoke; no hosted calls", allow_hosted_llm: false });
  expect((await api.findings(project.id)).run).toBeNull();
  const documentIds: string[] = [];
  for (const [fixture, kind] of [["contract_ru_boq", "contract"], ["boq_ru_arith_error", "boq"]]) {
    const bytes = await readFile(new URL(`../../datasets/synthetic/${fixture}.pdf`, import.meta.url));
    const uploaded = await api.upload(project.id, new File([bytes], `${fixture}.pdf`, { type: "application/pdf" }), kind);
    documentIds.push(uploaded.document_id);
    if (process.env.WEB_REVIEW_SMOKE_INLINE === "true") {
      // No worker consumption of unrelated jobs. Run this synthetic job only, using a
      // byte-identical fixture copy and all scratch files under web/. No backend edits.
      const storage = new URL("../.smoke-storage/", import.meta.url);
      const original = new URL(`originals/${project.id}/${uploaded.document_id}/original.pdf`, storage);
      await mkdir(new URL(".", original), { recursive: true });
      await writeFile(original, bytes);
      const tmp = new URL("../.smoke/tmp/", import.meta.url);
      await mkdir(tmp, { recursive: true });
      const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
      const code = [
        "import sys, uuid, time",
        "from pathlib import Path",
        "from qurylys.db.session import SessionLocal",
        "from qurylys.jobs.service import run_job",
        "from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner",
        "from qurylys.documents.service import start_job",
        "from qurylys.db.models import ProcessingJob",
        "from qurylys.storage import LocalStorage",
        "job_id = uuid.UUID(sys.argv[1])",
        "result = run_job(job_id, session_factory=SessionLocal, storage=LocalStorage(Path(sys.argv[2])), runner=PymupdfPipelineRunner()).value",
        "if result == 'skipped':",
        "    deadline = time.monotonic() + 30",
        "    while True:",
        "        with SessionLocal() as s:",
        "            job = s.get_one(ProcessingJob, job_id)",
        "            terminal = job.status in ('COMPLETED', 'PARTIALLY_COMPLETED', 'FAILED', 'CANCELLED')",
        "            doc_id = job.document_id",
        "        if terminal: break",
        "        if time.monotonic() > deadline: raise TimeoutError('Shared worker did not release synthetic job')",
        "        time.sleep(0.1)",
        // A shared worker may already have consumed the upload with older code.
        // Create a real, unpublished reprocess job for this new synthetic document only.
        "    with SessionLocal() as s:",
        "        body = start_job(s, lambda _: None, document_id=doc_id, kind='reprocess', methods=['rule'], idempotency_key=None)",
        "    result = run_job(uuid.UUID(body['id']), session_factory=SessionLocal, storage=LocalStorage(Path(sys.argv[2])), runner=PymupdfPipelineRunner()).value",
        "print(result)",
      ].join("\n");
      const result = await promisify(execFile)(`${backend}.venv/bin/python`, ["-B", "-c", code, uploaded.job_id, fileURLToPath(storage)], {
        cwd: backend, timeout: 30_000,
        env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", TMPDIR: fileURLToPath(tmp) },
      });
      console.info(`Synthetic job ${uploaded.job_id}: ${result.stdout.trim()}`);
    }
    const deadline = Date.now() + 45_000;
    let job = await api.job(uploaded.job_id);
    while (!["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(job.status) && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      job = await api.job(uploaded.job_id);
    }
    expect(job.status, JSON.stringify(job)).toBe("COMPLETED");
  }
  const preflight = await fetch(`${API_URL}/api/v1/projects/${project.id}/reviews`, { method: "OPTIONS", headers: { Origin: "http://localhost:3101", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,authorization" } });
  expect(preflight.status).toBe(200);
  expect(preflight.headers.get("access-control-allow-origin")).toBe("http://localhost:3101");
  let session = await api.startReview(project.id);
  const initial = structuredClone(session);
  expect(session.status).toBe("awaiting_review");
  expect(session.history).toEqual([]);
  expect(session.pending!.finding.rule_id).toBe("boq.line_arithmetic.v1");
  expect(session.pending!.model_suggestion).toBeNull();
  expect(session.pending!.finding.field_seqs).toBeDefined();
  expect(await api.reviewSession(session.session_id)).toEqual(session);
  const f = session.pending!.finding;
  const sources = findingSources({ ...f, affected_field_ids: f.field_ids, evidence: session.pending!.evidence });
  expect(sources.length).toBeGreaterThan(0);
  await expect(api.resumeReview(session.session_id, { ...sessionDecision(session.pending!, "dismiss", "stale version"), expected_version: 999 })).rejects.toMatchObject({ status: 409 });
  session = await api.reviewSession(session.session_id);
  expect(session.history).toHaveLength(1);
  expect(session.history[0].outcome).toBe("rejected");
  session = await api.resumeReview(session.session_id, sessionDecision(session.pending!, "dismiss", "Synthetic arithmetic case"));
  expect(session.pending!.finding.category).toBe("requires_review");
  expect(session.pending!.model_suggestion).toBeNull();
  let correctionPending = structuredClone(session.pending!);
  expect(correctionPending.finding.field_ids.length).toBeGreaterThan(0);
  const fields = (await Promise.all(documentIds.map(async (id) => (await api.fields(id)).map((field) => ({ ...field, documentId: id }))))).flat();
  const field = fields.find((item) => correctionPending.finding.field_ids.includes(item.id) && item.value_type === "decimal")!;
  expect(field.value_type).toBe("decimal");
  const corrected = "100.01";
  const initialInput = sessionDecision(correctionPending, "correct", "Synthetic stale checkpoint test", { fieldId: field.id, value: corrected });
  expect(initialInput.expected_field_seq).toBe(field.review_seq);
  // Missing precondition is rejected by the schema without advancing the graph.
  await expect(api.resumeReview(session.session_id, { ...initialInput, expected_field_seq: undefined })).rejects.toMatchObject({ status: 422 });
  expect(await api.reviewSession(session.session_id)).toEqual(session);
  const competing = await api.review(field.documentId, field.id, { action: "correct", value: "200.02", expected_seq: field.review_seq, reason_code: "wrong_value", comment: "Synthetic competing reviewer" });
  await expect(resumeReviewedSession(project.id, session.session_id, initialInput, { documentId: field.documentId, reviewSeq: field.review_seq })).rejects.toMatchObject({ status: 409 });
  // The server must also reject a stale version if a concurrent update beats preflight.
  await expect(api.resumeReview(session.session_id, initialInput)).rejects.toMatchObject({ status: 409 });
  const competingField = (await api.fields(field.documentId)).find((item) => item.id === field.id)!;
  expect(competingField.current_value).toBe("200.02");
  expect(competingField.review_seq).toBe(competing.seq);
  session = await api.reviewSession(session.session_id);
  expect(session.history.at(-1)?.outcome).toBe("rejected");
  correctionPending = structuredClone(session.pending!);
  expect(correctionPending.finding.field_seqs?.[field.id]).toBe(competing.seq);
  session = await resumeReviewedSession(project.id, session.session_id, sessionDecision(correctionPending, "correct", "Synthetic correction via review graph", { fieldId: field.id, value: corrected }), { documentId: field.documentId, reviewSeq: competing.seq });
  const afterFields = (await Promise.all(documentIds.map((id) => api.fields(id)))).flat();
  const after = afterFields.find((item) => item.id === field.id)!;
  expect(after.current_value).toBe(corrected);
  expect(after.normalized_value).toBe(field.normalized_value);
  expect(after.review_seq).toBe(competing.seq + 1);
  expect(after.reviews.at(-1)?.corrected_value).toBe(corrected);
  for (let step = 0; step < 5 && session.pending; step++) {
    session = await api.resumeReview(session.session_id, sessionDecision(session.pending, "confirm", "Synthetic remaining finding"));
  }
  expect(session.status).toBe("completed");
  expect(session.report?.complete).toBe(true);
  expect(session.history.map((entry) => entry.outcome)).toContain("rejected");
  expect(session.history.map((entry) => entry.decision)).toContain("correct");
  expect(session.report?.counts.by_status.confirmed).toBeGreaterThan(0);
  const html = renderToStaticMarkup(createElement(ReviewSessionSummary, { session }));
  expect(html).toContain("Подтверждённые замечания");
  expect(html).toContain("100.01");
  expect(await api.reviewSession(session.session_id)).toEqual(session);
  await expect(api.resumeReview(session.session_id, sessionDecision(correctionPending, "confirm", ""))).rejects.toMatchObject({ status: 409 });
  const empty = await api.createProject({ name: "Empty review smoke (synthetic)", description: "No documents", allow_hosted_llm: false });
  const emptySession = await api.startReview(empty.id);
  expect(emptySession.status).toBe("completed");
  expect(emptySession.history).toEqual([]);
  expect(emptySession.report?.counts.total).toBe(0);
  await mkdir(new URL("../.smoke/", import.meta.url), { recursive: true });
  await writeFile(new URL("../.smoke/review-api-smoke.json", import.meta.url), JSON.stringify({ project_id: project.id, initial, completed: session, empty_session: emptySession, reviews_transport: asgi ? "isolated production ASGI (not HTTP)" : "HTTP localhost:8001", inline: process.env.WEB_REVIEW_SMOKE_INLINE === "true", checked_at: new Date().toISOString() }, null, 2));
  vi.unstubAllGlobals();
}, 120_000);
