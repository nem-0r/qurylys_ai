import { describe, expect, it } from "vitest";
import {
  completionMatrix,
  EXPERIMENT_BADGES,
  isLive,
  outcomeCounts,
  RUN_BADGES,
} from "./research";
import {
  CONDITIONS,
  EXPERIMENT_STATUSES,
  RUN_STATUSES,
  type ResearchCall,
  type RunProgress,
} from "./api/research-types";
const progress: RunProgress = {
  run_id: "run",
  config_id: "config",
  dataset_id: "dataset",
  kind: "pilot",
  status: "incomplete",
  failure_reason: "budget",
  planned_calls: 90,
  by_status: { pending: 60, started: 1, terminal: 29 },
  by_outcome: { ok: 20, invalid_json: 4, schema_error: 3, infra_failure: 2 },
  cost_usd: "0.123456",
};
function call(id: string, patch: Partial<ResearchCall> = {}): ResearchCall {
  return {
    id,
    order_position: 0,
    sample_ref: "SYN",
    condition: "RU_STANDARD",
    repetition_index: 0,
    status: "pending",
    attempts: 0,
    outcome: null,
    failure_kind: null,
    finish_reason: null,
    error: null,
    raw_text: null,
    ...patch,
  };
}
describe("research progress", () => {
  it("groups model failures without treating them as pending or infra failures", () => {
    const counts = outcomeCounts(progress);
    expect(counts).toEqual({
      pending: 60,
      started: 1,
      ok: 20,
      model_failure: 7,
      infra_failure: 2,
    });
    expect(Object.values(counts).reduce((a, b) => a + b, 0)).toBe(
      progress.planned_calls,
    );
  });
  it("zero-fills missing outcomes for a newly planned run", () => {
    expect(
      outcomeCounts({
        ...progress,
        by_status: { pending: 90, started: 0, terminal: 0 },
        by_outcome: {},
      }),
    ).toEqual({
      pending: 90,
      started: 0,
      ok: 0,
      model_failure: 0,
      infra_failure: 0,
    });
  });
  it("builds six rows and zero-indexed repetitions, counting all terminal outcomes", () => {
    const rows = [
      call("1", { status: "terminal", outcome: "invalid_json" }),
      call("2", { status: "terminal", outcome: "infra_failure" }),
      call("3", { status: "started" }),
      call("4", {
        condition: "KZ_VARIANT",
        repetition_index: 2,
        status: "terminal",
        outcome: "ok",
      }),
    ];
    const matrix = completionMatrix([...rows, rows[0]], 3);
    expect(matrix.map((row) => row.condition)).toEqual(CONDITIONS);
    expect(matrix[0].cells).toEqual([
      { total: 3, terminal: 2 },
      { total: 0, terminal: 0 },
      { total: 0, terminal: 0 },
    ]);
    expect(matrix[3].cells[2]).toEqual({ total: 1, terminal: 1 });
  });
  it("replaces a stale duplicate with the current call state", () => {
    expect(
      completionMatrix(
        [call("1"), call("1", { status: "terminal", outcome: "ok" })],
        1,
      )[0].cells[0],
    ).toEqual({ total: 1, terminal: 1 });
  });
});
describe("research statuses", () => {
  it("keeps config lifecycle separate from run lifecycle", () => {
    expect(Object.keys(EXPERIMENT_BADGES)).toEqual([...EXPERIMENT_STATUSES]);
    expect(Object.keys(RUN_BADGES).sort()).toEqual([...RUN_STATUSES].sort());
    expect(EXPERIMENT_BADGES).not.toHaveProperty("pilot");
    expect(RUN_BADGES).not.toHaveProperty("frozen");
  });
  it.each(["planned", "in_progress", "paused", "incomplete"] as const)(
    "polls recoverable %s runs",
    (status) => expect(isLive(status)).toBe(true),
  );
  it.each(["completed", "failed", "cancelled"] as const)(
    "stops polling terminal %s runs",
    (status) => expect(isLive(status)).toBe(false),
  );
  it("does not present paused/incomplete as completed", () => {
    expect(RUN_BADGES.paused).toEqual({
      label: "Приостановлен",
      tone: "warning",
    });
    expect(RUN_BADGES.incomplete).toEqual({
      label: "Не завершён",
      tone: "warning",
    });
  });
});
