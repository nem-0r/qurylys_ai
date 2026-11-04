import { API_URL } from "./live-transport";
/** One synthetic project only; no documents, processing, models or hosted services. */
import { mkdir, writeFile } from "node:fs/promises";
import { expect, it } from "vitest";
import { api, ApiError, USE_MOCKS } from "../src/lib/api/client";

it("creates, reads and lists a synthetic bilingual project on 8001 and checks real input limits", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const name = "Synthetic RU/KZ project — Жоба құрылысы / Строительство ".padEnd(120, "Ө");
  const description = "Synthetic project-dialog transport smoke. No real documents. ".padEnd(2000, "Қ");
  const input = { name, description, allow_hosted_llm: false };
  const project = await api.createProject(input);
  expect(project).toMatchObject({ ...input, document_count: 0 });
  expect(project.id).toBeTruthy();
  expect(Number.isNaN(Date.parse(project.created_at))).toBe(false);
  expect(await api.project(project.id)).toEqual(project);
  const projects = await api.projects();
  expect(projects.filter((item) => item.id === project.id)).toEqual([project]);
  expect(await api.documents(project.id)).toEqual([]);
  const invalid: { scenario: string; status: number }[] = [];
  for (const [scenario, input] of [
    ["whitespace-only name", { name: "   ", description: null }],
    ["name over 120 characters", { name: `${name}Ө`, description: null }],
    ["description over 2000 characters", { name, description: `${description}Қ` }],
  ] as const) {
    const error = await api.createProject({ ...input, allow_hosted_llm: false }).then(
      () => null, (error: unknown) => error,
    );
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(422);
    invalid.push({ scenario, status: (error as ApiError).status });
  }
  const evidence = {
    checked_at: new Date().toISOString(), project_id: project.id, api_url: API_URL,
    created: project, list_contains_receipt_once: true, empty_documents: true, invalid,
    note: "Real HTTP transport only. Does not establish browser, focus or dialog behavior. No worker or model calls.",
  };
  const directory = new URL("../.smoke/", import.meta.url);
  await mkdir(directory, { recursive: true });
  await writeFile(new URL("projects-api-smoke.json", directory), JSON.stringify(evidence, null, 2));
  console.info(JSON.stringify({ project_id: project.id, invalid, api_url: API_URL }));
});
