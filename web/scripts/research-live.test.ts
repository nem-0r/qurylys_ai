import { API_URL } from "./live-transport";
/** Real HTTP inspection of fresh, synthetic-only research records. No freeze/hosted calls. */
import { execFile } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it } from "vitest";
import { USE_MOCKS, apiFetch } from "../src/lib/api/client";
import { researchApi } from "../src/lib/api/research";
import { ResearchAnalysisResults, analysisMissing } from "../src/components/research-analysis";
import { CallDetails, RunsPanel } from "../src/components/research-page";

it("discovers and renders real persisted synthetic pilot results and call ledger through port 8001", async () => {
  expect(USE_MOCKS).toBe(false); expect(API_URL).toBe("http://localhost:8001");
  const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
  const script = fileURLToPath(new URL("research-smoke.py", import.meta.url));
  const directory = fileURLToPath(new URL(`../.smoke/research-${Date.now()}/`, import.meta.url));
  await mkdir(directory, { recursive: true });
  const python = async (...args: string[]) => {
    const { stdout } = await promisify(execFile)(`${backend}.venv/bin/python`, ["-B", script, ...args], { cwd: backend, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", TMPDIR: directory }, timeout: 90_000, maxBuffer: 1024 * 1024 });
    return JSON.parse(stdout.trim().split("\n").at(-1)!);
  };
  const prepared = await python("prepare", directory);
  const experiment = await researchApi.createExperiment({ name: prepared.dataset_name, provider: "mock", model_id: "mock-web-results-smoke", prompt_version: "synthetic-smoke-v1", repetitions: 3, bootstrap_resamples: 100,
    params: { temperature: 0, top_p: 1, max_output_tokens: 2048 },
    prompt_template_text: { contract: { system: "Offline synthetic plumbing smoke; output an empty record.", user: "{document_text}" }, boq: { system: "Offline synthetic plumbing smoke; output empty lines.", user: "{document_text}" } },
    output_schema: { contract: { type: "object" }, boq: { type: "object" } },
  });
  expect(experiment.status).toBe("draft"); expect(experiment.freeze_sha256).toBeNull();
  expect(await researchApi.runs(experiment.id)).toEqual([]);
  const run = await researchApi.createRun(experiment.id, { kind: "pilot", dataset_id: prepared.dataset_id });
  expect(run.planned_calls).toBe(90);
  await researchApi.analysis(run.id).then(() => expect.fail("no analysis before scoring"), (error) => expect(analysisMissing(error)).toBe(true));
  const executed = await python("execute", directory, run.id, experiment.id);
  const runs = await researchApi.runs(experiment.id);
  expect(runs).toHaveLength(1); expect(runs[0]).toMatchObject({ id: run.id, status: "completed", config_id: experiment.id });
  const progress = await researchApi.progress(run.id);
  expect(progress).toMatchObject({ config_id: experiment.id, dataset_id: prepared.dataset_id, by_status: { terminal: 90, pending: 0, started: 0 }, cost_usd: "0" });
  const analysis = await researchApi.analysis(run.id);
  expect(analysis.run_id).toBe(run.id); expect(analysis.is_pilot).toBe(true);
  expect([...analysis.variants].sort()).toEqual(["ALL", "EXCL_INFRA"]);
  expect([...new Set(analysis.contrasts.map((row) => row.analysis_variant))].sort()).toEqual(["ALL", "ALL_BOQ5", "EXCL_INFRA", "EXCL_INFRA_BOQ5"]);
  expect([...new Set(analysis.contrasts.filter((row) => row.family === "primary").map((row) => row.contrast_id))].sort()).toEqual(["S1", "S2", "S3"]);
  expect(analysis.contrasts.filter((row) => row.analysis_variant.endsWith("_BOQ5")).every((row) => row.family === "sensitivity" && row.doc_type === "boq" && row.field_name === "__macro__" && row.p_holm === "" && row.decision === "")).toBe(true);
  expect([...analysis.analysis_run_ids].sort()).toEqual([...executed.analysis_run_ids].sort());
  for (const [name, actual] of [["condition_accuracy", analysis.condition_accuracy], ["contrasts", analysis.contrasts]] as const) {
    const csv = await readFile(`${directory}/exports/${name}.csv`, "utf8");
    const [header, ...lines] = csv.trimEnd().split("\n");
    const columns = header.split(",");
    expect(actual).toEqual(lines.map((line) => Object.fromEntries(line.split(",").map((value, i) => [columns[i], value]))));
  }
  expect(analysis.contrasts.filter((row) => row.family === "primary").every((row) => row.decision === "pilot_not_confirmatory")).toBe(true);
  const rendered = renderToStaticMarkup(createElement(ResearchAnalysisResults, { analysis }));
  expect(rendered).toContain("Договоры · Все вызовы"); expect(rendered).toContain("Сметы · Все вызовы");
  expect(rendered).toContain("не подтверждают исследовательские гипотезы"); expect(rendered).toContain(analysis.analysis_plan_sha256);
  const client = new QueryClient(); client.setQueryData(["research-runs", experiment.id], runs);
  const listed = renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(RunsPanel, { experiment })));
  expect(listed).toContain(run.id); expect(listed).not.toContain("API не предоставляет список");
  const calls = await researchApi.calls(run.id, { limit: 200, include_raw: true });
  expect(calls.items).toHaveLength(90);
  for (const call of calls.items) { expect(call.rendered_prompt_sha256).toMatch(/^[a-f\d]{64}$/); expect(call.latency_ms).toBe(0); expect(call.cost_usd).toBe("0.000000"); }
  const details = renderToStaticMarkup(createElement(CallDetails, { call: calls.items[0] }));
  expect(details).toContain(calls.items[0].rendered_prompt_sha256); expect(details).not.toContain("API не возвращает");
  const preflight = await fetch(`${API_URL}/api/v1/research/runs/${run.id}/analysis`, { method: "OPTIONS", headers: { Origin: "http://localhost:3101", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization,content-type" } });
  expect(preflight.status).toBe(200); expect(preflight.headers.get("access-control-allow-origin")).toBe("http://localhost:3101");
  await expect(apiFetch(`/research/runs/${crypto.randomUUID()}/analysis`)).rejects.toMatchObject({ status: 404 });
  const artifact = { config_id: experiment.id, run_id: run.id, dataset_id: prepared.dataset_id, analysis_run_ids: analysis.analysis_run_ids, calls: calls.items.length, condition_rows: analysis.condition_accuracy.length, contrast_rows: analysis.contrasts.length, directory, warnings: executed.warnings,
    note: "Real HTTP reads/writes on 8001; only fresh synthetic pilot executed inline with production offline DefaultMock (empty answers). Exact persisted CSV rows checked. No config/dataset freeze, hosted/model service calls or backend edits. This is HTTP/component QA, not browser/Celery/LLM accuracy evidence." };
  await writeFile(new URL("../.smoke/research-api-smoke.json", import.meta.url), JSON.stringify(artifact, null, 2));
  console.info(JSON.stringify(artifact));
}, 120_000);
