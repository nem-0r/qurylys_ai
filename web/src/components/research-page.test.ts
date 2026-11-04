import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import type { Experiment, ResearchCall, ResearchRun, RunProgress } from "@/lib/api/research-types";
import { CallDetails, RunDetail, RunsPanel } from "./research-page";

const experiment: Experiment = { id: "config", name: "SYN", path: "A", status: "draft", provider: "mock", model_id: "mock", is_hosted: false, hosted_opt_in: false, prompt_version: "v1", call_order_seed: "123", model_seed: "124", bootstrap_seed: "125", repetitions: 3, budget_cap_usd: null, derived_from_id: null, freeze_sha256: null, freeze_manifest: null, frozen_at: null, created_at: "2026-01-01" };
const run: ResearchRun = { id: "server-cli-run", config_id: "config", dataset_id: "synthetic-dataset", kind: "pilot", status: "completed", planned_calls: 90, failure_reason: null };
const progress: RunProgress = { run_id: run.id, config_id: run.config_id, dataset_id: run.dataset_id, kind: "pilot", status: "completed", planned_calls: 90, by_status: { pending: 0, started: 0, terminal: 90 }, by_outcome: { ok: 90 }, cost_usd: "0.000000", failure_reason: null };
const render = (client: QueryClient, component: React.ReactNode) => renderToStaticMarkup(createElement(QueryClientProvider, { client }, component));

describe("server research run inspection", () => {
  it("discovers CLI runs from the server cache in a fresh browser without localStorage", () => {
    const client = new QueryClient();
    client.setQueryData(["research-runs", "config"], [run]);
    const html = render(client, createElement(RunsPanel, { experiment }));
    expect(html).toContain("server-cli-run"); expect(html).toContain("включая созданные через CLI"); expect(html).not.toContain("API не предоставляет список");
  });
  it("reports an empty server list explicitly", () => {
    const client = new QueryClient(); client.setQueryData(["research-runs", "config"], []);
    expect(render(client, createElement(RunsPanel, { experiment }))).toContain("У этой конфигурации пока нет прогонов");
  });
  it("blocks all controls, calls and results when a manually opened run belongs elsewhere", () => {
    const client = new QueryClient(); client.setQueryData(["research-progress", run.id], { ...progress, config_id: "other-config", status: "planned" });
    const html = render(client, createElement(RunDetail, { id: run.id, repetitions: 3, configId: "config", onChange: async () => {} }));
    expect(html).toContain("другой конфигурации"); expect(html).toContain("other-config");
    expect(html).not.toContain("Запустить"); expect(html).not.toContain("Отменить прогон"); expect(html).not.toContain("Инспектор вызовов"); expect(html).not.toContain("Результаты анализа");
  });
  it("shows verified configuration/dataset IDs and execution completion without an accuracy claim", () => {
    const client = new QueryClient(); client.setQueryData(["research-progress", run.id], progress);
    const html = render(client, createElement(RunDetail, { id: run.id, repetitions: 3, configId: "config", onChange: async () => {} }));
    expect(html).toContain("synthetic-dataset"); expect(html).toContain("Config ID"); expect(html).toContain("это завершённость исполнения, не точность"); expect(html).toContain("Результаты анализа");
  });
  it("renders real call ledger values including zero and exact cost as escaped text", () => {
    const call: ResearchCall = { id: "call", order_position: 1, sample_ref: "<script>", condition: "KZ_VARIANT", repetition_index: 0, status: "terminal", attempts: 2, outcome: "ok", failure_kind: null, finish_reason: "stop", error: null, raw_text: "<script>raw</script>", rendered_prompt_sha256: "a".repeat(64), latency_ms: 0, input_tokens: 123, output_tokens: 0, cost_usd: "0.000000000001" };
    const html = renderToStaticMarkup(createElement(CallDetails, { call }));
    expect(html).toContain("a".repeat(64)); expect(html).toContain("0.000000000001"); expect(html).toContain("<code>0</code>"); expect(html).toContain("<code>123</code>"); expect(html).not.toContain("API не возвращает"); expect(html).not.toContain("<script>");
  });
});
