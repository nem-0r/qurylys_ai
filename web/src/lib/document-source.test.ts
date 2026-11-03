import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resolveObjectURL } from "node:buffer";

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_USE_MOCKS", "false");
  vi.stubEnv("NEXT_PUBLIC_API_TOKEN", "synthetic-test-token");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe("document source lifetime", () => {
  it("shares one downloaded PDF URL and revokes it once on disposal", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("%PDF-synthetic"));
    vi.stubGlobal("fetch", fetch);
    const revoke = vi.spyOn(URL, "revokeObjectURL");
    const { connectDocumentSource } = await import("./document-source");
    const ready = vi.fn();
    const failed = vi.fn();
    const dispose = connectDocumentSource({ id: "doc" }, ready, failed);
    await vi.waitFor(() => expect(ready).toHaveBeenCalledTimes(1));
    const url = ready.mock.calls[0][0];
    expect(url).toMatch(/^blob:/);
    expect(await resolveObjectURL(url)?.text()).toBe("%PDF-synthetic");
    expect(fetch).toHaveBeenCalledTimes(1);
    dispose();
    dispose();
    expect(revoke).toHaveBeenCalledExactlyOnceWith(url);
    expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
    expect(failed).not.toHaveBeenCalled();
  });
  it("aborts pending work and ignores late responses after document changes", async () => {
    let resolve!: (response: Response) => void;
    const fetch = vi.fn().mockImplementation(() => new Promise<Response>((done) => { resolve = done; }));
    vi.stubGlobal("fetch", fetch);
    const create = vi.spyOn(URL, "createObjectURL");
    const { connectDocumentSource } = await import("./document-source");
    const ready = vi.fn();
    const failed = vi.fn();
    const dispose = connectDocumentSource({ id: "old" }, ready, failed);
    dispose();
    expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
    resolve(new Response("%PDF-old"));
    await new Promise((done) => setTimeout(done, 0));
    expect(create).not.toHaveBeenCalled();
    expect(ready).not.toHaveBeenCalled();
    expect(failed).not.toHaveBeenCalled();
  });
  it("reports download errors and allows a fresh explicit attempt", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(new Response("", { status: 401 })).mockResolvedValueOnce(new Response("%PDF-retry"));
    vi.stubGlobal("fetch", fetch);
    const { connectDocumentSource } = await import("./document-source");
    const ready = vi.fn();
    const failed = vi.fn();
    const first = connectDocumentSource({ id: "doc" }, ready, failed);
    await vi.waitFor(() => expect(failed).toHaveBeenCalledWith(expect.objectContaining({ status: 401 })));
    expect(fetch).toHaveBeenCalledTimes(1);
    first();
    const second = connectDocumentSource({ id: "doc" }, ready, failed);
    await vi.waitFor(() => expect(ready).toHaveBeenCalledTimes(1));
    second();
  });
});
