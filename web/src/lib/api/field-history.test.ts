import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
beforeEach(() => vi.resetModules());
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe("field review history transport", () => {
  it("encodes document/field IDs and opaque cursors, with authentication and cancellation on every page", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false"); vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001"); vi.stubEnv("NEXT_PUBLIC_API_TOKEN", "synthetic-token");
    const first = { items: [{ id: "r2", corrected_value: "9007199254740993.01" }], next_cursor: "a+/=" };
    const fetch = vi.fn().mockResolvedValueOnce(Response.json(first)).mockResolvedValueOnce(Response.json({ items: [{ id: "r1" }], next_cursor: null }));
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client"); const controller = new AbortController();
    expect(await api.fieldReviewsPage("doc/a", "field b", null, controller.signal)).toEqual(first);
    expect((await api.fieldReviewsPage("doc/a", "field b", first.next_cursor)).next_cursor).toBeNull();
    expect(fetch.mock.calls[0][0]).toBe("http://localhost:8001/api/v1/documents/doc%2Fa/fields/field%20b/reviews?limit=50");
    expect(fetch.mock.calls[1][0]).toBe("http://localhost:8001/api/v1/documents/doc%2Fa/fields/field%20b/reviews?limit=50&cursor=a%2B%2F%3D");
    expect(fetch.mock.calls[0][1].signal).toBe(controller.signal);
    for (const [, init] of fetch.mock.calls) { expect(init.headers.get("Authorization")).toBe("Bearer synthetic-token"); expect(init.redirect).toBe("error"); }
  });
  it("surfaces history failures instead of substituting demo/empty data", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false"); vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ title: "History unavailable" }, { status: 503 })));
    const { api } = await import("./client"); await expect(api.fieldReviewsPage("doc", "field")).rejects.toMatchObject({ status: 503 });
  });
  it("paginates only actual mock actions beyond the inline cap and preserves snapshots across new decisions", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true"); const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
    const { api } = await import("./client");
    expect(await api.fieldReviewsPage("demo-contract", "f-number")).toEqual({ items: [], next_cursor: null });
    for (let seq = 0; seq < 55; seq++) await api.review("demo-contract", "f-number", { action: "correct", expected_seq: seq, value: `Synthetic-${seq + 1}`, reason_code: "wrong_value" });
    const field = (await api.fields("demo-contract"))[0];
    expect(field.reviews_truncated).toBe(true); expect(field.review_seq).toBe(55);
    expect(field.reviews.map((review) => review.seq)).toEqual(Array.from({ length: 20 }, (_, i) => i + 36));
    const first = await api.fieldReviewsPage("demo-contract", "f-number");
    expect(first.items.map((review) => review.seq)).toEqual(Array.from({ length: 50 }, (_, i) => 55 - i));
    first.items[0].comment = "Mutated local response";
    await api.review("demo-contract", "f-number", { action: "correct", expected_seq: 55, value: "Synthetic-56", reason_code: "wrong_value" });
    const second = await api.fieldReviewsPage("demo-contract", "f-number", first.next_cursor);
    expect(second.items.map((review) => review.seq)).toEqual([5, 4, 3, 2, 1]); expect(second.next_cursor).toBeNull();
    const refreshed = await api.fieldReviewsPage("demo-contract", "f-number");
    expect(refreshed.items[0].seq).toBe(56); expect(refreshed.items[1].comment).toBeNull();
    expect(field.review_seq).toBe(55); expect((await api.fields("demo-contract"))[0].normalized_value).toBe("DEMO-001");
    expect(fetch).not.toHaveBeenCalled();
  });
  it("keeps empty complete mock fields separate and rejects mismatched identities and cursors", async () => {
    vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "true"); const { api } = await import("./client");
    expect((await api.fields("demo-contract"))[0].reviews_truncated).toBe(false);
    expect(await api.fieldReviewsPage("demo-contract", "f-number")).toEqual({ items: [], next_cursor: null });
    await expect(api.fieldReviewsPage("demo-boq", "f-number")).rejects.toMatchObject({ status: 404 });
    await expect(api.fieldReviewsPage("demo-contract", "f-number", "bad")).rejects.toMatchObject({ status: 400 });
  });
});
