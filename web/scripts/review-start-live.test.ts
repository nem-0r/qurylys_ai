import { API_URL } from "./live-transport";
/** Empty synthetic projects only; no uploads, workers or model analysis. */
import { mkdir, writeFile } from "node:fs/promises";
import { expect, it } from "vitest";
import { api, ApiError, USE_MOCKS } from "../src/lib/api/client";

it("starts isolated synthetic review sessions, restores receipts and rejects decisions on completed sessions over HTTP", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const results = [];
  for (const label of ["A", "B"]) {
    const project = await api.createProject({
      name: `Synthetic review start ${label} — Тексеру / Проверка`,
      description: "Empty-project HTTP lifecycle smoke. No real documents or model analysis.",
      allow_hosted_llm: false,
    });
    expect(await api.documents(project.id)).toEqual([]);
    const receipt = await api.startReview(project.id);
    expect(receipt).toMatchObject({ project_id: project.id, status: "completed", pending: null, history: [], progress: { decisions_made: 0, decisions_applied: 0, open_in_queue: 0, validation_status: "completed" } });
    expect(receipt.report).toMatchObject({ project_id: project.id, session_id: receipt.session_id, complete: true, counts: { total: 0 }, remaining_open: [], model_assisted_suggestions: [] });
    expect(await api.reviewSession(receipt.session_id)).toEqual(receipt);
    const error = await api.resumeReview(receipt.session_id, { decision: "confirm", finding_id: "00000000-0000-4000-8000-000000000000", expected_version: 1, comment: "Synthetic terminal-session check" }).then(() => null, (error: unknown) => error);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(409);
    expect(await api.reviewSession(receipt.session_id)).toEqual(receipt);
    results.push({ project_id: project.id, receipt, terminal_resume_status: (error as ApiError).status });
  }
  expect(results[0].receipt.session_id).not.toBe(results[1].receipt.session_id);
  expect(await api.reviewSession(results[0].receipt.session_id)).toEqual(results[0].receipt);
  const schema = await (await fetch(`${API_URL}/openapi.json`)).json();
  const schemaHasCorrectionSequence = Object.hasOwn(schema.components.schemas.ResumeBody.properties, "expected_field_seq");
  const directory = new URL("../.smoke/", import.meta.url);
  await mkdir(directory, { recursive: true });
  await writeFile(new URL("review-start-api-smoke.json", directory), JSON.stringify({
    checked_at: new Date().toISOString(), api_url: API_URL, results,
    schema_has_expected_field_seq: schemaHasCorrectionSequence,
    note: "Real HTTP transport and empty-project checkpoint persistence. Does not establish pending corrections, browser routing, focus or worker behavior. No documents or model analysis.",
  }, null, 2));
  console.info(JSON.stringify({ projects: results.map((result) => result.project_id), api_url: API_URL, schema_has_expected_field_seq: schemaHasCorrectionSequence }));
}, 30_000);
