import { ApiError } from "../client";
import type {
  CallsOptions,
  Experiment,
  ExperimentCreate,
  FreezeInput,
  ResearchCall,
  ResearchAnalysis,
  ResearchRun,
  RunAction,
  RunCreate,
  RunProgress,
} from "../research-types";
import { CONDITIONS } from "../research-types";
const copy = <T>(value: T): T => structuredClone(value);
const configs: Experiment[] = [
  {
    id: "demo-experiment",
    name: "Синтетический пилот (mock)",
    path: "A",
    status: "draft",
    provider: "mock",
    model_id: "mock-offline",
    is_hosted: false,
    hosted_opt_in: false,
    prompt_version: "v1",
    call_order_seed: "100000000000000001",
    model_seed: "100000000000000002",
    bootstrap_seed: "100000000000000003",
    repetitions: 3,
    budget_cap_usd: null,
    derived_from_id: null,
    freeze_sha256: null,
    freeze_manifest: null,
    frozen_at: null,
    created_at: new Date().toISOString(),
  },
];
const specs = new Map<string, ExperimentCreate>();
const runs = new Map<string, ResearchRun>();
const callRows = new Map<string, ResearchCall[]>();
function refused(title: string, details: string[] = [], status = 409): never {
  throw new ApiError(status, { title, status, details });
}
function config(id: string) {
  return (
    configs.find((c) => c.id === id) ?? refused("Experiment not found", [], 404)
  );
}
function run(id: string) {
  return runs.get(id) ?? refused("Run not found", [], 404);
}
async function hash(value: unknown) {
  return [
    ...new Uint8Array(
      await crypto.subtle.digest(
        "SHA-256",
        new TextEncoder().encode(JSON.stringify(value)),
      ),
    ),
  ]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}
export const researchMock = {
  async experimentsPage(cursor?: string | null) {
    const offset = Number(cursor ?? 0);
    return {
      items: copy(configs.slice(offset, offset + 50)),
      next_cursor: offset + 50 < configs.length ? String(offset + 50) : null,
    };
  },
  async experiment(id: string) {
    return copy(config(id));
  },
  async createExperiment(input: ExperimentCreate): Promise<Experiment> {
    if (
      configs.some(
        (c) =>
          c.name === input.name &&
          c.model_id === input.model_id &&
          c.prompt_version === input.prompt_version,
      )
    )
      refused("Experiment already exists");
    for (const type of ["contract", "boq"]) {
      const template = input.prompt_template_text[type] as
        { system?: string; user?: string } | undefined;
      if (!template?.system || !template?.user?.includes("{document_text}"))
        refused("invalid prompt template", [type], 422);
    }
    const seeds = await Promise.all(
      ["order", "model", "bootstrap"].map(async (purpose) =>
        BigInt(
          `0x${(await hashSeed(`qurylys/${input.name}/${purpose}/v1`)).slice(0, 15)}`,
        ).toString(),
      ),
    );
    const row: Experiment = {
      ...copy(configs[0]),
      id: crypto.randomUUID(),
      name: input.name,
      provider: input.provider,
      model_id: input.model_id,
      path: input.path ?? "A",
      prompt_version: input.prompt_version,
      status: "draft",
      freeze_manifest: null,
      freeze_sha256: null,
      frozen_at: null,
      is_hosted: input.is_hosted ?? false,
      hosted_opt_in: input.hosted_opt_in ?? false,
      repetitions: input.repetitions ?? 3,
      budget_cap_usd: input.budget_cap_usd ?? null,
      derived_from_id: input.derived_from_id ?? null,
      call_order_seed: seeds[0],
      model_seed: seeds[1],
      bootstrap_seed: seeds[2],
      created_at: new Date().toISOString(),
    };
    configs.unshift(row);
    specs.set(row.id, copy(input));
    return copy(row);
  },
  async freeze(id: string, input: FreezeInput) {
    const row = config(id);
    if (row.frozen_at) refused("config is already frozen");
    if (
      ![input.normalization_sha256, input.scoring_sha256].every((s) =>
        /^[a-f\d]{64}$/i.test(s),
      )
    )
      refused("freeze refused", ["64-char sha256 required"], 422);
    const spec = specs.get(id);
    row.freeze_manifest = {
      path: row.path,
      model: {
        provider: row.provider,
        model_id: row.model_id,
        model_version: spec?.model_version ?? null,
        model_digest: spec?.model_digest ?? null,
        is_hosted: row.is_hosted,
        hosted_opt_in: row.hosted_opt_in,
      },
      params: spec?.params ?? {},
      normalization: {
        sha256: input.normalization_sha256,
        version: input.normalization_version ?? null,
      },
      scoring_sha256: input.scoring_sha256,
      prompt_sha256: await hash(spec?.prompt_template_text ?? {}),
      schema_sha256: await hash(spec?.output_schema ?? {}),
      seeds: {
        order: row.call_order_seed,
        model: row.model_seed,
        bootstrap: row.bootstrap_seed,
      },
      repetitions: row.repetitions,
      dataset: input.dataset_id ? { dataset_id: input.dataset_id } : null,
      software_versions: input.software_versions ?? null,
    };
    row.freeze_sha256 = await hash(row.freeze_manifest);
    row.frozen_at = new Date().toISOString();
    row.status = "frozen";
    return copy(row);
  },
  async createRun(id: string, input: RunCreate) {
    const cfg = config(id);
    if (input.kind === "final") {
      const problems = [];
      if (cfg.status !== "frozen") problems.push("config is not frozen");
      if (!cfg.freeze_manifest?.dataset)
        problems.push("config was not frozen against this dataset");
      if (
        ![...runs.values()].some(
          (r) =>
            r.config_id === id &&
            r.kind === "pilot" &&
            r.status === "completed",
        )
      )
        problems.push("no completed pilot run in the config derivation chain");
      if (
        [...runs.values()].some(
          (r) =>
            r.config_id === id &&
            r.kind === "final" &&
            r.status !== "cancelled",
        )
      )
        problems.push("a final run already exists for this config");
      if (problems.length) refused("final run refused", problems);
    }
    const row: ResearchRun = {
      id: crypto.randomUUID(),
      config_id: id,
      dataset_id: input.dataset_id || "mock-synthetic-dataset",
      kind: input.kind,
      status: "planned",
      planned_calls: 6 * cfg.repetitions,
      failure_reason: null,
    };
    runs.set(row.id, row);
    callRows.set(
      row.id,
      CONDITIONS.flatMap((condition, i) =>
        Array.from({ length: cfg.repetitions }, (_, repetition_index) => ({
          id: crypto.randomUUID(),
          order_position: i * cfg.repetitions + repetition_index,
          sample_ref: "SYN-MOCK-001",
          condition,
          repetition_index,
          status: "pending",
          attempts: 0,
          outcome: null,
          failure_kind: null,
          finish_reason: null,
          error: null,
          raw_text: null,
        })),
      ),
    );
    return copy(row);
  },
  async progress(id: string): Promise<RunProgress> {
    const row = run(id),
      calls = callRows.get(id)!;
    // Explicit mock execution: advances only when polled, never supplies accuracy.
    if (row.status === "in_progress") {
      const next = calls.find((c) => c.status !== "terminal");
      if (next)
        Object.assign(next, {
          status: "terminal",
          outcome: "ok",
          failure_kind: "none",
          attempts: 1,
          finish_reason: "stop",
          raw_text: '{"mock":true}',
        });
      if (calls.every((c) => c.status === "terminal")) row.status = "completed";
    }
    return {
      run_id: id,
      config_id: row.config_id,
      dataset_id: row.dataset_id,
      kind: row.kind,
      status: row.status,
      failure_reason: row.failure_reason,
      planned_calls: row.planned_calls,
      by_status: {
        pending: calls.filter((c) => c.status === "pending").length,
        started: calls.filter((c) => c.status === "started").length,
        terminal: calls.filter((c) => c.status === "terminal").length,
      },
      by_outcome: { ok: calls.filter((c) => c.outcome === "ok").length },
      cost_usd: "0",
    };
  },
  async runs(id: string): Promise<ResearchRun[]> {
    config(id);
    return copy([...runs.values()].filter((row) => row.config_id === id));
  },
  async analysis(id: string): Promise<ResearchAnalysis> {
    run(id);
    // Demo execution supplies no gold labels or measured analysis.
    throw new ApiError(404, { status: 404, type: "urn:qurylys:analysis-not-found", title: "No analysis for this run" });
  },
  async calls(id: string, options: CallsOptions) {
    run(id);
    const after = options.cursor ? Number(atob(options.cursor)) : -1;
    const rows = callRows
      .get(id)!
      .filter(
        (c) =>
          c.order_position > after &&
          (!options.status || c.status === options.status),
      );
    const items = copy(rows.slice(0, options.limit ?? 50)).map((c) => ({
      ...c,
      raw_text: options.include_raw ? c.raw_text : null,
    }));
    return {
      items,
      next_cursor:
        rows.length > items.length
          ? btoa(String(items.at(-1)!.order_position))
          : null,
    };
  },
  async control(id: string, action: RunAction) {
    const row = run(id);
    const allowed = {
      start: ["planned", "incomplete", "paused"],
      pause: ["in_progress"],
      resume: ["paused", "incomplete", "in_progress"],
      cancel: ["planned", "in_progress", "paused", "incomplete"],
    };
    if (!allowed[action].includes(row.status))
      refused(`cannot ${action} a ${row.status} run`);
    row.status =
      action === "cancel"
        ? "cancelled"
        : action === "pause"
          ? "paused"
          : "in_progress";
    return copy(row);
  },
};
async function hashSeed(text: string) {
  return [
    ...new Uint8Array(
      await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)),
    ),
  ]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}
