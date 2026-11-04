import { API_URL } from "./live-transport";
/** Explicit local-only synthetic BoQ processing and presentation smoke. No models. */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";
import { boqSources } from "../src/lib/boq";
import { BoqLines } from "../src/components/boq-lines";

it("processes real RU/KZ synthetic BoQs and renders every row with cell-level PDF sources", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const project = await api.createProject({ name: "BoQ Analyzer smoke (synthetic)", description: "Local deterministic RU/KZ fixtures; no model calls", allow_hosted_llm: false });
  const results = [];
  for (const fixture of ["boq_ru_grid", "boq_kk_split_rows"]) {
    const bytes = await readFile(new URL(`../../datasets/synthetic/${fixture}.pdf`, import.meta.url));
    const uploaded = await api.upload(project.id, new File([bytes], `${fixture}.pdf`, { type: "application/pdf" }), "boq");
    // A running worker may already have finished by this first GET.
    expect(Array.isArray((await api.boqLines(uploaded.document_id)).lines)).toBe(true);
    if (process.env.WEB_BOQ_SMOKE_INLINE === "true") {
      const storage = new URL("../.smoke-storage/", import.meta.url);
      const original = new URL(`originals/${project.id}/${uploaded.document_id}/original.pdf`, storage);
      await mkdir(new URL(".", original), { recursive: true });
      await writeFile(original, bytes);
      const tmp = new URL("../.smoke/tmp/", import.meta.url);
      await mkdir(tmp, { recursive: true });
      const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
      const code = [
        "import sys, uuid", "from pathlib import Path", "from qurylys.db.session import SessionLocal",
        "from qurylys.jobs.service import run_job", "from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner",
        "from qurylys.storage import LocalStorage",
        "print(run_job(uuid.UUID(sys.argv[1]), session_factory=SessionLocal, storage=LocalStorage(Path(sys.argv[2])), runner=PymupdfPipelineRunner()).value)",
      ].join("\n");
      const result = await promisify(execFile)(`${backend}.venv/bin/python`, ["-B", "-c", code, uploaded.job_id, fileURLToPath(storage)], {
        cwd: backend, timeout: 30_000, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", TMPDIR: fileURLToPath(tmp) },
      });
      console.info(`${fixture}: ${result.stdout.trim()}`);
    }
    const deadline = Date.now() + 45_000;
    let job = await api.job(uploaded.job_id);
    while (!["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(job.status) && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      job = await api.job(uploaded.job_id);
    }
    expect(job.status, JSON.stringify(job)).toBe("COMPLETED");
    const data = await api.boqLines(uploaded.document_id);
    const pages = await api.pages(uploaded.document_id);
    const golden = JSON.parse(await readFile(new URL(`../../datasets/synthetic/${fixture}.json`, import.meta.url), "utf8"));
    expect(data.extraction_run_id).toBeTruthy();
    const items = data.lines.filter((l) => l.row_kind === "item");
    expect(items).toHaveLength(golden.expected_items.length);
    expect(data.lines.map((l) => l.row_index)).toEqual(data.lines.map((_, i) => i));
    const html = renderToStaticMarkup(createElement(BoqLines, { data, pages, onSource: () => {} }));
    for (const [i, line] of items.entries()) {
      const want = golden.expected_items[i];
      expect(line.item_code).toBe(want.item_code);
      expect(line.description).toBe(want.description);
      expect(html).toContain(line.description!);
      for (const role of ["quantity", "unit_price", "line_total"] as const) {
        // Compare normalized strings only; never convert money to a JS float.
        const canonical = (s: string) => s.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
        expect(typeof line[role]).toBe("string");
        expect(canonical(line[role]!)).toBe(canonical(want[role]));
      }
      const sources = boqSources(line, pages);
      expect(sources.find((s) => s.key === "cell:quantity")?.evidence).toBeDefined();
      for (const source of sources) expect(pages.some((p) => p.page_no === source.page)).toBe(true);
    }
    if (fixture === "boq_ru_grid") expect(new Set(data.lines.map((l) => l.row_kind))).toEqual(new Set(["section", "item", "total", "vat", "total_with_vat"]));
    if (fixture === "boq_kk_split_rows") {
      expect(items.find((l) => l.item_code === "2")?.parse_flags).toContain("continuation_merged");
      expect(items.find((l) => l.item_code === "3")?.parse_flags).toContain("values_on_next_row");
    }
    results.push({ fixture, document_id: uploaded.document_id, job_id: uploaded.job_id, data, pages });
  }
  await mkdir(new URL("../.smoke/", import.meta.url), { recursive: true });
  await writeFile(new URL("../.smoke/boq-api-smoke.json", import.meta.url), JSON.stringify({ project_id: project.id, inline: process.env.WEB_BOQ_SMOKE_INLINE === "true", results, checked_at: new Date().toISOString() }, null, 2));
}, 120_000);
