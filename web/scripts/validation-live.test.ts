import { API_URL } from "./live-transport";
/** Explicit local smoke. Creates only synthetic data; never calls models. */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";
import { findingSources } from "../src/lib/validation";
import { ValidationResults } from "../src/components/validation-page";

it("validates real synthetic contract/BoQ, renders findings, reviews with conflicts, and reruns", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const project = await api.createProject({ name: "Validation web smoke (synthetic)", description: "Synthetic fixture smoke; no hosted calls", allow_hosted_llm: false });
  expect((await api.findings(project.id)).run).toBeNull();
  const documentIds: string[] = [];
  for (const [fixture, kind] of [["contract_ru_boq", "contract"], ["boq_ru_arith_error", "boq"]]) {
    const bytes = await readFile(new URL(`../../datasets/synthetic/${fixture}.pdf`, import.meta.url));
    const uploaded = await api.upload(project.id, new File([bytes], `${fixture}.pdf`, { type: "application/pdf" }), kind);
    documentIds.push(uploaded.document_id);
    if (process.env.WEB_VALIDATION_SMOKE_INLINE === "true") {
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
        "import sys, uuid",
        "from pathlib import Path",
        "from qurylys.db.session import SessionLocal",
        "from qurylys.jobs.service import run_job",
        "from qurylys.jobs.runner import get_runner",
        "from qurylys.storage import LocalStorage",
        "print(run_job(uuid.UUID(sys.argv[1]), session_factory=SessionLocal, storage=LocalStorage(Path(sys.argv[2])), runner=get_runner()).value)",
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
  const preflight = await fetch(`${API_URL}/api/v1/projects/${project.id}/validate`, { method: "OPTIONS", headers: { Origin: "http://localhost:3101", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type" } });
  expect(preflight.status).toBe(200);
  expect(preflight.headers.get("access-control-allow-origin")).toBe("http://localhost:3101");
  const run = await api.validate(project.id);
  expect(run.status, run.error ?? "").toBe("completed");
  const results = await api.findings(project.id);
  expect(results.run?.id).toBe(run.id);
  expect(results.counts.total).toBe(results.items.length);
  const arithmetic = results.items.find((f) => f.rule_id === "boq.line_arithmetic.v1");
  expect(arithmetic).toBeDefined();
  expect(arithmetic!.severity).toBe("error");
  expect(typeof arithmetic!.expected).toBe("string");
  expect(arithmetic!.affected_boq_line_ids.length).toBeGreaterThan(0);
  const compare = results.items.find((f) => f.rule_id === "compare.contract_boq_total.v1");
  expect(compare).toBeDefined();
  const citedDocs = findingSources(compare!).map((s) => new URL(s.href, "http://localhost").searchParams.get("document"));
  expect(new Set(citedDocs)).toEqual(new Set(documentIds));
  const html = renderToStaticMarkup(createElement(ValidationResults, { data: results }));
  expect(html).toContain("Арифметические расхождения");
  expect(html).toContain("Ошибка");
  for (const source of findingSources(arithmetic!)) {
    const params = new URL(source.href, "http://localhost").searchParams;
    expect((await api.pages(params.get("document")!)).some((p) => String(p.page_no) === params.get("page"))).toBe(true);
  }
  const reviewed = await api.updateFinding(arithmetic!.id, { status: "confirmed", expected_version: arithmetic!.version, comment: "Synthetic API smoke confirmation" });
  expect(reviewed.status).toBe("confirmed");
  expect(reviewed.version).toBe(arithmetic!.version + 1);
  expect(reviewed.events?.at(-1)?.comment).toBe("Synthetic API smoke confirmation");
  await expect(api.updateFinding(arithmetic!.id, { status: "dismissed", expected_version: arithmetic!.version })).rejects.toMatchObject({ status: 409 });
  const detail = await api.finding(arithmetic!.id);
  expect(detail.status).toBe("confirmed");
  const dismissed = await api.updateFinding(detail.id, { status: "dismissed", expected_version: detail.version, comment: "Synthetic dismissal for carry-over check" });
  expect(dismissed.events?.filter((e) => e.event_type === "status_changed")).toHaveLength(2);
  const rerun = await api.validate(project.id);
  expect(rerun.status).toBe("completed");
  const latest = await api.findings(project.id);
  const carried = latest.items.find((f) => f.rule_id === arithmetic!.rule_id && f.subject_key === arithmetic!.subject_key);
  expect(carried?.status).toBe("dismissed");
  expect(carried?.previous_finding_id).toBe(arithmetic!.id);
  await expect(api.updateFinding(arithmetic!.id, { status: "open", expected_version: dismissed.version })).rejects.toMatchObject({ status: 409 });
  expect((await api.finding(arithmetic!.id)).events).toEqual(dismissed.events);
  const artifact = { project_id: project.id, document_ids: documentIds, run_id: run.id, rerun_id: rerun.id, finding_id: arithmetic!.id, counts: results.counts, processing: process.env.WEB_VALIDATION_SMOKE_INLINE === "true" ? "direct run_job, real deterministic runner, web-local fixture copies" : "Celery worker", checks: "synthetic uploads + completed jobs, CORS, validate, all findings, rendered HTML, multi-document evidence, PATCH, 409 stale/superseded, history, dismissed carry-over" };
  await writeFile(new URL("../.smoke/validation-api-smoke.json", import.meta.url), JSON.stringify(artifact, null, 2));
  console.info(JSON.stringify(artifact));
}, 120_000);
