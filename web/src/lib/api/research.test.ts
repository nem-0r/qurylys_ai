import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
describe("research wire contract", () => {
  it("loads server runs and persisted analysis through same-origin GETs, retaining CSV decimals/seeds", async () => {
    vi.stubEnv("QURYLYS_API_TOKEN", "test-research-token");
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json([{ id: "run", config_id: "config/a" }]))
      .mockResolvedValueOnce(Response.json({ run_id: "run", contrasts: [{ estimate_pp: "-0.123456789012", bootstrap_seed: "1152921504606846975", p_holm: "" }] }));
    vi.stubGlobal("fetch", fetch);
    const { researchApi } = await import("./research");
    expect(await researchApi.runs("config/a")).toEqual([{ id: "run", config_id: "config/a" }]);
    expect((await researchApi.analysis("run/a")).contrasts[0]).toEqual({ estimate_pp: "-0.123456789012", bootstrap_seed: "1152921504606846975", p_holm: "" });
    expect(fetch.mock.calls.map((c) => c[0])).toEqual(["/api/v1/research/experiments/config%2Fa/runs", "/api/v1/research/runs/run%2Fa/analysis"]);
    for (const [, init] of fetch.mock.calls) {
      expect(init.method).toBeUndefined(); expect(new Headers(init.headers).get("authorization")).toBeNull();
    }
  });
  it.each([404, 409, 500])("preserves analysis HTTP %s problems without substituting demo metrics", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ status, title: "Analysis unavailable", type: "urn:qurylys:analysis-export-unavailable" }, { status })));
    const { researchApi } = await import("./research");
    await expect(researchApi.analysis("run")).rejects.toMatchObject({ status, problem: { type: "urn:qurylys:analysis-export-unavailable" } });
  });
  it("uses the same-origin BFF by default and follows experiment cursors", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "");
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(
        Response.json({
          items: [{ id: "a", status: "draft" }],
          next_cursor: "opaque+/=",
        }),
      )
      .mockResolvedValueOnce(
        Response.json({
          items: [{ id: "b", status: "frozen" }],
          next_cursor: null,
        }),
      );
    vi.stubGlobal("fetch", fetch);
    const { researchApi } = await import("./research");
    expect(await researchApi.experiments()).toEqual([
      { id: "a", status: "draft" },
      { id: "b", status: "frozen" },
    ]);
    expect(fetch.mock.calls.map((c) => c[0])).toEqual([
      "/api/v1/research/experiments?limit=50",
      "/api/v1/research/experiments?limit=50&cursor=opaque%2B%2F%3D",
    ]);
  });
  it("ignores legacy public API origins in the browser", async () => {
    vi.stubGlobal("window", {});
    vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001/");
    const fetch = vi.fn().mockResolvedValue(Response.json({ id: "config" }));
    vi.stubGlobal("fetch", fetch);
    const { researchApi } = await import("./research");
    await researchApi.experiment("config");
    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/research/experiments/config",
    );
  });
  it("preserves exact seeds and leaves escaped raw output strings intact", async () => {
    const { parseResearchJson } = await import("./research");
    const raw =
      '{"call_order_seed":1152921504606846975,"freeze_manifest":{"seeds":{"model":999999999999999999}},"raw_text":"<script>123456789012345678</script> \\"model\\": 999999999999999999","repetitions":3,"cost_usd":"0.000123"}';
    expect(parseResearchJson(raw)).toEqual({
      call_order_seed: "1152921504606846975",
      freeze_manifest: { seeds: { model: "999999999999999999" } },
      raw_text:
        '<script>123456789012345678</script> "model": 999999999999999999',
      repetitions: 3,
      cost_usd: "0.000123",
    });
  });
  it("encodes run IDs, opaque call cursors and requests raw output only when asked", async () => {
    const fetch = vi
      .fn()
      .mockImplementation(() =>
        Promise.resolve(Response.json({ items: [], next_cursor: null })),
      );
    vi.stubGlobal("fetch", fetch);
    const { researchApi } = await import("./research");
    await researchApi.calls("run/a", {
      cursor: "NTk=",
      status: "terminal",
      include_raw: true,
    });
    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/research/runs/run%2Fa/calls?limit=50&include_raw=true&cursor=NTk%3D&status=terminal",
    );
  });
  it("loads the complete matrix plan without raw output across all call pages", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(
        Response.json({ items: [{ id: "one" }], next_cursor: "next" }),
      )
      .mockResolvedValueOnce(
        Response.json({ items: [{ id: "two" }], next_cursor: null }),
      );
    vi.stubGlobal("fetch", fetch);
    const { researchApi } = await import("./research");
    expect(await researchApi.allCalls("run")).toEqual([
      { id: "one" },
      { id: "two" },
    ]);
    expect(fetch.mock.calls[1][0]).toContain("include_raw=false&cursor=next");
  });
  it("sends create/freeze/run and all four control requests to the actual routes", async () => {
    const fetch = vi
      .fn()
      .mockImplementation(() =>
        Promise.resolve(Response.json({ id: "result" })),
      );
    vi.stubGlobal("fetch", fetch);
    const { researchApi } = await import("./research");
    const input = {
      name: "x",
      provider: "mock",
      model_id: "m",
      prompt_version: "v1",
      prompt_template_text: {},
      output_schema: {},
    };
    await researchApi.createExperiment(input);
    await researchApi.freeze("config", {
      normalization_sha256: "a".repeat(64),
      scoring_sha256: "b".repeat(64),
    });
    await researchApi.createRun("config", {
      kind: "pilot",
      dataset_id: "dataset",
    });
    for (const action of ["start", "pause", "resume", "cancel"] as const)
      await researchApi.control("run", action);
    expect(fetch.mock.calls.map((c) => new URL(c[0], "http://web.test").pathname)).toEqual([
      "/api/v1/research/experiments",
      "/api/v1/research/experiments/config/freeze",
      "/api/v1/research/experiments/config/runs",
      ...["start", "pause", "resume", "cancel"].map(
        (a) => `/api/v1/research/runs/run/${a}`,
      ),
    ]);
    expect(fetch.mock.calls.every((c) => c[1].method === "POST")).toBe(true);
    expect(JSON.parse(fetch.mock.calls[2][1].body)).toEqual({
      kind: "pilot",
      dataset_id: "dataset",
    });
  });
  it("surfaces backend final-run refusal details with no mock fallback", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json(
          {
            title: "final run refused",
            details: [
              "config is not frozen",
              "no completed pilot run in the config derivation chain",
            ],
          },
          { status: 409 },
        ),
      ),
    );
    const { researchApi } = await import("./research");
    const { errorText } = await import("../research");
    try {
      await researchApi.createRun("config", { kind: "final" });
      expect.fail("must refuse");
    } catch (error) {
      expect(errorText(error)).toContain(
        "no completed pilot run in the config derivation chain",
      );
    }
  });
});
describe("research mock wire parity", () => {
  it("creates a planned pilot, controls it, and exposes cursor pages without synthetic accuracy", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true");
    const { researchApi } = await import("./research");
    const config = (await researchApi.experiments())[0];
    expect(config.status).toBe("draft");
    expect(config).not.toHaveProperty("results");
    const run = await researchApi.createRun(config.id, { kind: "pilot" });
    expect(await researchApi.runs(config.id)).toEqual([run]);
    expect(await researchApi.progress(run.id)).toMatchObject({ config_id: config.id, dataset_id: run.dataset_id });
    await expect(researchApi.analysis(run.id)).rejects.toMatchObject({ status: 404, problem: { type: "urn:qurylys:analysis-not-found" } });
    expect((await researchApi.progress(run.id)).by_status).toEqual({
      pending: 18,
      started: 0,
      terminal: 0,
    });
    const first = await researchApi.calls(run.id, { limit: 2 });
    const second = await researchApi.calls(run.id, {
      limit: 2,
      cursor: first.next_cursor,
    });
    expect(second.items[0].order_position).toBeGreaterThan(
      first.items[1].order_position,
    );
    await expect(researchApi.control(run.id, "pause")).rejects.toThrow();
    await researchApi.control(run.id, "start");
    await researchApi.control(run.id, "pause");
    expect((await researchApi.progress(run.id)).status).toBe("paused");
    await researchApi.control(run.id, "resume");
    expect((await researchApi.progress(run.id)).by_outcome.ok).toBe(1);
    await researchApi.control(run.id, "cancel");
    expect((await researchApi.progress(run.id)).status).toBe("cancelled");
    await expect(
      researchApi.createRun(config.id, { kind: "final" }),
    ).rejects.toThrow("final run refused");
  });
});


it("downloads exact persisted artifact bytes with a pinned analysis via authenticated same-origin GET", async () => {
  const source = "field,accuracy\ncontract_number,0.123456789012\n";
  const fetch = vi.fn().mockResolvedValue(new Response(source, { headers: { "Content-Type": "text/csv" } }));
  vi.stubGlobal("fetch", fetch);
  const { researchApi } = await import("./research");
  const blob = await researchApi.downloadExport("run/a", "condition_accuracy.csv", "analysis/b");
  expect(await blob.text()).toBe(source);
  expect(fetch).toHaveBeenCalledExactlyOnceWith("/api/v1/research/runs/run%2Fa/exports/condition_accuracy.csv?analysis_id=analysis%2Fb", expect.objectContaining({ credentials: "same-origin" }));
  expect(fetch.mock.calls[0][1].headers.has("Authorization")).toBe(false);
});

it("preserves corrupt-export problems instead of downloading a fabricated result", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ type: "urn:qurylys:analysis-export-unavailable", title: "Modified", status: 409 }, { status: 409 })));
  const { researchApi } = await import("./research");
  await expect(researchApi.downloadExport("run", "analysis.json")).rejects.toMatchObject({ status: 409 });
});
