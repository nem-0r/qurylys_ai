// @vitest-environment jsdom
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { JOB_STATUSES, type DocumentRecord, type Evidence, type ExtractedField, type Job } from "@/lib/api/types";
import type { RunProgress } from "@/lib/api/research-types";
import { JOB_BADGES, STATUS_TONES } from "@/lib/status";
import { locatedFieldEvidence } from "@/lib/evidence";
import { dictionaries, type Locale } from "@/lib/locale-store";
import { api } from "@/lib/api/client";
import { LocalePreview } from "./i18n-provider";
import { FieldCard } from "./field-card";
import { CallBadge, EvidenceBadge, JobBadge, MethodBadge, StatusBadge } from "./ui/badge";
import { StatusSummary } from "./ui/status-summary";
import { ProjectStatusSummary } from "./project-status-summary";
import { ResearchStatusSummary } from "./research-status-summary";

const evidence: Evidence = { page_no: 1, bbox: [10, 20, 40, 50], page_width: 100, page_height: 200, text_span: null, source: "text" };
const field = { evidence_status: "located", evidence: [evidence], current_value: "100" };
const progress: RunProgress = { run_id: "run", config_id: "config", dataset_id: "synthetic", kind: "pilot", status: "in_progress", planned_calls: 12, failure_reason: null, cost_usd: "0", by_status: { pending: 2, started: 1, terminal: 9 }, by_outcome: { ok: 4, invalid_json: 2, schema_error: 1, infra_failure: 1 } };
let root: Root, host: HTMLDivElement, client: QueryClient;
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); client.clear(); host.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
async function show(child: ReactNode, locale: Locale = "ru") {
  await act(async () => root.render(createElement(LocalePreview, { locale }, createElement(QueryClientProvider, { client }, child))));
}
function legend(label: string) {
  const row = [...host.querySelectorAll("li")].find((row) => row.textContent?.includes(label));
  if (!row) throw new Error(`Missing summary label ${label}`);
  return Number(row.querySelector("strong")?.getAttribute("data-count"));
}

describe("semantic status communication", () => {
  it.each(["ru", "kk"] as const)("all eight jobs retain a visible %s label and a decorative glyph", async (locale) => {
    await show(createElement("div", null, JOB_STATUSES.map((status) => createElement(JobBadge, { key: status, status }))), locale);
    for (const [index, status] of JOB_STATUSES.entries()) {
      const badge = host.querySelectorAll(".badge")[index];
      expect(badge.textContent).toBe(dictionaries[locale].jobs[status]);
      expect(badge.querySelector('svg[aria-hidden="true"]')).not.toBeNull();
      expect(badge.classList.contains(`badge-${JOB_BADGES[status].tone}`)).toBe(true);
      expect(badge.hasAttribute("data-live")).toBe(["QUEUED", "PROCESSING", "RETRYING"].includes(status));
    }
    expect(host.querySelectorAll('[role="status"]')).toHaveLength(0); // callers control live-region scope
  });
  it("six tones have distinct glyphs and cancellation never uses success", async () => {
    await show(createElement("div", null, STATUS_TONES.map((tone) => createElement(StatusBadge, { tone, key: tone }, tone))));
    const glyphs = [...host.querySelectorAll(".badge svg")].map((svg) => svg.innerHTML);
    expect(new Set(glyphs).size).toBe(6);
    expect(JOB_BADGES.CANCELLED.tone).toBe("muted");
  });
  it("processing motion is disabled by the global reduced-motion override", () => {
    const css = readFileSync("src/app/globals.css", "utf8");
    expect(css).toMatch(/\.status-live-icon\s*\{[^}]*animation:/);
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)\s*\{\s*\*\s*\{[^}]*animation: none !important/);
  });
  it.each(["ru", "kk"] as const)("renders all extraction methods and unknown values honestly in %s", async (locale) => {
    const methods = ["rule", "ocr", "llm", "vlm", "future_method<script>"];
    await show(createElement("div", null, methods.map((method) => createElement(MethodBadge, { key: method, method }))), locale);
    for (const label of Object.values(dictionaries[locale].analyzer.methods)) expect(host.textContent).toContain(label);
    expect(host.querySelectorAll(".status-pill")).toHaveLength(5);
    expect(host.querySelector("script")).toBeNull();
    expect(host.textContent).toContain("future_method<script>");
  });
  it.each(["unlocated", "not_applicable", "future_status"])("does not invent coordinates for %s", async (evidence_status) => {
    await show(createElement(EvidenceBadge, { field: { ...field, evidence_status } }));
    expect(host.textContent).toBe(dictionaries.ru.ui.evidenceUnlocated);
    expect(host.querySelector(".badge-warning")).not.toBeNull();
  });
  it.each([
    { bbox: [10, 20, 10, 30] }, { bbox: [0, 0, NaN, 30] }, { bbox: [-1, 0, 3, 4] },
    { bbox: [0, 0, 101, 30] }, { page_width: 0 }, { page_no: 0 }, { page_no: 1.5 },
  ])("rejects unusable location geometry %j", (invalid) => {
    expect(locatedFieldEvidence({ ...field, evidence: [{ ...evidence, ...invalid } as Evidence] })).toBeUndefined();
  });
  it("selects the first valid source after unusable geometry and distinguishes missing values", async () => {
    expect(locatedFieldEvidence({ ...field, evidence: [{ ...evidence, page_no: 0 }, evidence] })).toBe(evidence);
    await show(createElement(EvidenceBadge, { field }));
    expect(host.textContent).toBe(dictionaries.ru.ui.evidenceLocated);
    expect(host.querySelector(".badge-info")).not.toBeNull();
    await show(createElement(EvidenceBadge, { field: { ...field, current_value: null, evidence: [] } }));
    expect(host.querySelector(".badge-neutral")).not.toBeNull();
  });
  it.each(["ru", "kk"] as const)("summarizes disjoint research buckets, including missing outcomes, in %s", async (locale) => {
    await show(createElement(ResearchStatusSummary, { progress }), locale);
    const t = dictionaries[locale];
    expect(legend(t.ui.callOk)).toBe(4);
    expect(legend(t.ui.callPending)).toBe(2);
    expect(legend(t.ui.noOutcome)).toBe(1);
    const counts = [...host.querySelectorAll("[data-count]")].map((n) => Number(n.getAttribute("data-count")));
    expect(counts.reduce((a, b) => a + b, 0)).toBe(12);
    expect(host.querySelector('.status-summary-heading > span')?.textContent).toBe("12");
    expect(host.querySelector('.status-summary-bar')?.getAttribute("aria-hidden")).toBe("true");
    await show(createElement(ResearchStatusSummary, { progress: { ...progress, status: "paused" } }), locale);
    expect(host.querySelector('[data-live]')).toBeNull();
  });
  it.each(["ru", "kk"] as const)("labels model outcomes as schema validity, with errors and absent outcomes distinct in %s", async (locale) => {
    await show(createElement("div", null, ["ok", "invalid_json", "schema_error", "infra_failure", null].map((value) => createElement(CallBadge, { key: value ?? "null", value }))), locale);
    expect(host.textContent).toContain(dictionaries[locale].ui.callOk);
    expect(host.textContent).toContain(dictionaries[locale].ui.noOutcome);
    expect(host.querySelectorAll(".badge-danger")).toHaveLength(3);
    expect(host.querySelectorAll(".badge-success")).toHaveLength(1);
  });
  it("shows zero and an explicit empty message without a fabricated colored segment", async () => {
    await show(createElement(StatusSummary, { label: "Empty <script>", items: [{ key: "empty", count: 0, label: "No data", tone: "neutral" }] }));
    expect(host.textContent).toContain(dictionaries.ru.ui.summaryEmpty);
    expect(legend("No data")).toBe(0);
    expect(host.querySelector(".status-segment")).toBeNull();
    expect(host.querySelector("script")).toBeNull();
  });
  it("reacts to shared live job cache updates without a second polling request", async () => {
    const documents = [{ id: "d1" }, { id: "d2" }, { id: "d3" }] as DocumentRecord[];
    const job = { id: "job", status: "QUEUED" } as Job;
    client.setQueryData(["jobs", "d1"], [job]); client.setQueryData(["jobs", "d2"], []);
    // third document has no response; it must not be counted as completed or as having no jobs.
    const histories = vi.spyOn(api, "jobs").mockImplementation(() => new Promise(() => {}));
    const fetchJob = vi.spyOn(api, "job");
    await show(createElement(ProjectStatusSummary, { documents }));
    expect(legend(dictionaries.ru.jobs.QUEUED)).toBe(1);
    expect(legend(dictionaries.ru.projects.noJobs)).toBe(1);
    expect(legend(dictionaries.ru.ui.statusUnavailable)).toBe(1);
    expect(histories).toHaveBeenCalledExactlyOnceWith("d3");
    expect(fetchJob).not.toHaveBeenCalled();
    await act(async () => { client.setQueryData(["job", "job"], { ...job, status: "COMPLETED" }); await new Promise((r) => setTimeout(r, 10)); });
    expect(legend(dictionaries.ru.jobs.COMPLETED)).toBe(1); expect(legend(dictionaries.ru.jobs.QUEUED)).toBe(0);
    await show(createElement(ProjectStatusSummary, { documents }), "kk");
    expect(legend(dictionaries.kk.jobs.COMPLETED)).toBe(1);
    expect(fetchJob).not.toHaveBeenCalled();
    await act(async () => {
      client.getQueryCache().find({ queryKey: ["job", "job"], exact: true })!.setState({ status: "error", error: new Error("offline") });
      await new Promise((r) => setTimeout(r, 10));
    });
    expect(legend(dictionaries.kk.ui.statusUnavailable)).toBe(2); expect(legend(dictionaries.kk.jobs.COMPLETED)).toBe(0);
  });
  it("keeps human rejection distinct from a value that extraction did not find", async () => {
    const extracted: ExtractedField = { ...field, id: "f", field_name: "total_amount", value_type: "decimal", raw_value: "100", normalized_value: "100", candidate_value: null, review_seq: 1, method: "rule", rule_id: "demo", uncalibrated_confidence: null, validation_status: "unchecked", current_value: null, reviews: [{ id: "r", field_id: "f", seq: 1, action: "reject", corrected_value: null, resulting_value: null, reason_code: "wrong_value", comment: null, reviewer: "local", created_at: "2026-11-04T00:00:00Z" }] };
    await show(createElement(FieldCard, { field: extracted, documentId: "d", active: false, onSource: () => {} }));
    const pills = host.querySelector(".field-statuses");
    expect(pills?.textContent).toContain(dictionaries.ru.ui.rejected);
    expect(pills?.textContent).not.toContain(dictionaries.ru.ui.notFound);
    expect(pills?.textContent).not.toContain(dictionaries.ru.ui.reviewPending);
    await show(createElement(FieldCard, { field: { ...extracted, normalized_value: null, raw_value: null, evidence: [], evidence_status: "not_applicable", review_seq: 0, reviews: [] }, documentId: "d", active: false, onSource: () => {} }));
    expect(host.querySelector(".field-statuses")?.textContent).toContain(dictionaries.ru.ui.notFound);
    expect([...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === dictionaries.ru.analyzer.noSource)?.disabled).toBe(true);
  });
  it("preserves accessible labels in server output", () => {
    expect(renderToStaticMarkup(createElement(StatusBadge, { tone: "danger" }, "Failed"))).toContain("Failed");
  });
});
