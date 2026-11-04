import { API_URL } from "./live-transport";
/** Explicit synthetic-only lifecycle smoke against localhost:8001. */
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";
import { JobStatusPanel } from "../src/components/job-progress";
import { jobPollInterval } from "../src/lib/api/polling";
import { ru } from "../src/lib/i18n";

it("cancels queued and executing synthetic jobs, preserves originals, and reprocesses after cancellation", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  // Inline processing is explicit and scoped to the new synthetic job IDs below.
  expect(process.env.WEB_JOBS_SMOKE_INLINE).toBe("true");
  const artifactDir = new URL("../.smoke/", import.meta.url);
  const scratch = new URL("tmp/", artifactDir);
  await mkdir(scratch, { recursive: true });
  const project = await api.createProject({ name: "Job cancellation smoke (synthetic)", description: "Local lifecycle check; no model calls", allow_hosted_llm: false });
  const bytes = await readFile(new URL("../public/demo-contract.pdf", import.meta.url));
  const upload = await api.upload(project.id, new File([bytes], "synthetic-cancel.pdf", { type: "application/pdf" }), "contract");
  const document = await api.document(upload.document_id);
  const sha = (value: Uint8Array) => createHash("sha256").update(value).digest("hex");
  expect((await api.job(upload.job_id)).status).toBe("QUEUED");
  const queued = await api.cancelJob(upload.job_id);
  expect(queued).toMatchObject({ status: "CANCELLED", cancel_requested: true, attempts: 0 });
  expect(queued.finished_at).not.toBeNull();
  expect(await api.job(queued.id)).toEqual(queued);
  await expect(api.cancelJob(queued.id)).rejects.toMatchObject({ status: 409 });
  expect(await api.fields(document.id)).toEqual([]);

  const storage = new URL("../.smoke-storage/", import.meta.url);
  const original = new URL(`originals/${project.id}/${document.id}/original.pdf`, storage);
  await mkdir(new URL(".", original), { recursive: true });
  await writeFile(original, bytes);
  const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
  const python = promisify(execFile);
  const code = [
    "import sys, time, uuid",
    "from pathlib import Path",
    "from qurylys.db.session import SessionLocal",
    "from qurylys.jobs.service import run_job",
    "from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner",
    "from qurylys.storage import LocalStorage",
    "class GatedRunner:",
    "    def run(self, path):",
    "        deadline = time.monotonic() + 15",
    "        while not Path(sys.argv[3]).exists():",
    "            if time.monotonic() > deadline: raise TimeoutError('synthetic smoke gate')",
    "            time.sleep(0.05)",
    "        return PymupdfPipelineRunner().run(path)",
    "runner = GatedRunner() if sys.argv[3] != '-' else PymupdfPipelineRunner()",
    "print(run_job(uuid.UUID(sys.argv[1]), session_factory=SessionLocal, storage=LocalStorage(Path(sys.argv[2])), runner=runner).value)",
  ].join("\n");
  const run = (id: string, release: string) => python(`${backend}.venv/bin/python`, ["-B", "-c", code, id, fileURLToPath(storage), release], {
    cwd: backend, timeout: 25_000, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", TMPDIR: fileURLToPath(scratch) },
  });

  const active = await api.reprocess(document.id);
  const release = new URL(`cancel-release-${active.id}`, scratch);
  // The gate delays the real runner only; no fabricated output or state transition.
  const worker = run(active.id, fileURLToPath(release));
  // Attach rejection immediately so an early Python failure stays handled.
  void worker.catch(() => {});
  let requested;
  let workerResult;
  try {
    let processing = await api.job(active.id);
    const deadline = Date.now() + 10_000;
    while (processing.status !== "PROCESSING" && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 100));
      processing = await api.job(active.id);
    }
    expect(processing.status).toBe("PROCESSING");
    requested = await api.cancelJob(active.id);
    expect(requested).toMatchObject({ status: "PROCESSING", cancel_requested: true, attempts: 1, finished_at: null });
    expect(jobPollInterval(requested, 3)).not.toBe(false);
    const html = renderToStaticMarkup(createElement(JobStatusPanel, { job: requested, cancelling: false, onCancel: () => {} }));
    expect(html).toContain(ru.jobs.cancelRequested);
    expect(html).not.toContain(ru.jobs.CANCELLED);
  } finally {
    await writeFile(release, "release synthetic runner\n");
    workerResult = await worker;
  }
  expect(workerResult.stdout.trim().split("\n").at(-1)).toBe("cancelled");
  const cancelled = await api.job(active.id);
  expect(cancelled).toMatchObject({ status: "CANCELLED", cancel_requested: true, attempts: 1 });
  expect(cancelled.finished_at).not.toBeNull();
  expect(jobPollInterval(cancelled, 3)).toBe(false);
  const fresh = await api.reprocess(document.id);
  expect(fresh.cancel_requested).toBe(false);
  await run(fresh.id, "-");
  const completed = await api.job(fresh.id);
  expect(completed.status).toBe("COMPLETED");
  const fields = await api.fields(document.id);
  expect(fields).toHaveLength(7);
  await expect(api.cancelJob(fresh.id)).rejects.toMatchObject({ status: 409 });
  expect(await api.fields(document.id)).toEqual(fields);
  expect(sha(new Uint8Array(await (await api.original(document)).arrayBuffer()))).toBe(sha(bytes));
  expect((await api.jobs(document.id)).map((job) => job.id)).toEqual([fresh.id, active.id, queued.id]);
  const preflight = await fetch(`${API_URL}/api/v1/jobs/${fresh.id}/cancel`, { method: "OPTIONS", headers: { Origin: "http://localhost:3101", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type" } });
  expect(preflight.status).toBe(200);
  expect(preflight.headers.get("access-control-allow-origin")).toBe("http://localhost:3101");
  const artifact = { project_id: project.id, document_id: document.id, queued_cancel: queued, requested_cancel: requested, processing_cancel: cancelled, reprocessed: completed, original_sha256: sha(bytes), fields: fields.length, checks: "Real HTTP upload/cancel/409/CORS/original/reprocess; PROCESSING request rendered, real deterministic runner cooperatively stops, later job completes. Inline job runner only; Celery delivery and browser interaction not verified." };
  await writeFile(new URL("jobs-api-smoke.json", artifactDir), JSON.stringify(artifact, null, 2));
  console.info(JSON.stringify(artifact));
}, 60_000);
