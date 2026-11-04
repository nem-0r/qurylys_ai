import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GET, POST, PATCH, HEAD, OPTIONS } from "./route";
const local = "http://localhost:3101";
const request = (path = "/api/v1/projects", init?: RequestInit) => new Request(local + path, init);
beforeEach(() => { vi.stubEnv("QURYLYS_API_URL", "http://localhost:8001"); vi.stubEnv("QURYLYS_API_TOKEN", "synthetic-server-secret"); });
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });
describe("server-only streaming BFF", () => {
  it("attaches only server credentials to a fixed upstream, retaining query encoding", async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json({ items: [] })); vi.stubGlobal("fetch", fetch);
    const response = await GET(request("/api/v1/projects?cursor=a%2B%2F%3D", { headers: { authorization: "Bearer browser-value", cookie: "private=browser", host: "localhost:3101", "x-forwarded-host": "evil.test", "x-request-id": "req", origin: local } }));
    const [url, init] = fetch.mock.calls[0];
    expect(String(url)).toBe("http://localhost:8001/api/v1/projects?cursor=a%2B%2F%3D");
    expect(init.headers.get("authorization")).toBe("Bearer synthetic-server-secret"); expect(init.headers.get("x-request-id")).toBe("req");
    for (const name of ["cookie", "host", "x-forwarded-host", "origin"]) expect(init.headers.has(name)).toBe(false);
    expect(init).toMatchObject({ redirect: "manual", cache: "no-store" }); expect(await response.text()).not.toContain("synthetic-server-secret");
  });
  it("uses the actual Host when Next canonicalizes a loopback URL, without trusting forwarded hosts", async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({}))); vi.stubGlobal("fetch", fetch);
    const valid = await GET(request(undefined, { headers: { host: "127.0.0.1:3101", origin: "http://127.0.0.1:3101", "x-forwarded-host": "untrusted.test" } }));
    expect(valid.status).toBe(200);
    const invalid = await GET(request(undefined, { headers: { host: "127.0.0.1:3101", origin: "https://untrusted.test", "x-forwarded-host": "untrusted.test" } }));
    expect(invalid.status).toBe(403); expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("accepts same-origin writes behind TLS termination while still checking the actual Host", async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({}))); vi.stubGlobal("fetch", fetch);
    expect((await POST(request(undefined, { method: "POST", headers: { host: "workspace.example", origin: "https://workspace.example", "x-forwarded-proto": "https" } }))).status).toBe(200);
    expect((await POST(request(undefined, { method: "POST", headers: { host: "workspace.example", origin: "https://untrusted.test", "x-forwarded-proto": "https", "x-forwarded-host": "untrusted.test" } }))).status).toBe(403);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it.each([undefined, ""])("supports open local upstream (%s) without forwarding browser auth", async (token) => {
    vi.stubEnv("QURYLYS_API_TOKEN", token); const fetch = vi.fn().mockResolvedValue(Response.json({})); vi.stubGlobal("fetch", fetch);
    await GET(request(undefined, { headers: { authorization: "Bearer untrusted" } })); expect(fetch.mock.calls[0][1].headers.has("authorization")).toBe(false);
  });
  it("passes multipart as the original stream, retaining boundary and idempotency key", async () => {
    const body = new FormData(); body.append("file", new File(["%PDF-synthetic"], "synthetic.pdf")); body.append("doc_type", "contract");
    const incoming = request(undefined, { method: "POST", body, headers: { "idempotency-key": "selection-key" } });
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (_url, init) => {
      expect(init.body).toBe(incoming.body); expect(init.duplex).toBe("half");
      expect(init.headers.get("content-type")).toBe(incoming.headers.get("content-type")); expect(init.headers.get("idempotency-key")).toBe("selection-key");
      const form = await new Response(init.body, { headers: init.headers }).formData();
      expect(await (form.get("file") as File).text()).toBe("%PDF-synthetic"); expect(form.get("doc_type")).toBe("contract");
      return Response.json({ job_id: "job" }, { status: 202, headers: { Location: "/api/v1/jobs/job" } });
    }));
    const response = await POST(incoming); expect(response.status).toBe(202); expect(response.headers.get("location")).toBe("/api/v1/jobs/job");
  });
  it("returns a streaming PDF before completion, retaining Range, validators and metadata", async () => {
    let finish!: () => void;
    const stream = new ReadableStream({ start(controller) { controller.enqueue(new TextEncoder().encode("%PDF")); finish = () => { controller.enqueue(new TextEncoder().encode("-data")); controller.close(); }; } });
    const metadata = { "content-type": "application/pdf", "content-range": "bytes 0-8/90", "content-length": "9", "accept-ranges": "bytes", etag: '"synthetic"', "x-request-id": "req", "content-disposition": 'inline; filename="synthetic.pdf"' };
    const fetch = vi.fn().mockResolvedValue(new Response(stream, { status: 206, headers: metadata })); vi.stubGlobal("fetch", fetch);
    const response = await GET(request("/api/v1/documents/doc/file", { headers: { range: "bytes=0-8", "if-range": '"synthetic"' } }));
    for (const [name, value] of Object.entries({ range: "bytes=0-8", "if-range": '"synthetic"', "accept-encoding": "identity" })) expect(fetch.mock.calls[0][1].headers.get(name)).toBe(value);
    expect(response.status).toBe(206); for (const [name, value] of Object.entries(metadata)) expect(response.headers.get(name)).toBe(value);
    const reader = response.body!.getReader(); expect(new TextDecoder().decode((await reader.read()).value)).toBe("%PDF"); finish();
    expect(new TextDecoder().decode((await reader.read()).value)).toBe("-data"); expect((await reader.read()).done).toBe(true);
  });
  it.each([401, 409, 416, 422, 429, 503])("preserves HTTP %i, problem bytes, challenge and retry advice", async (status) => {
    const body = JSON.stringify({ title: "Synthetic problem", existing_id: "doc", request_id: "req" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(body, { status, headers: { "content-type": "application/problem+json", "x-request-id": "req", "www-authenticate": "Bearer", "retry-after": "5" } })));
    const response = await PATCH(request(undefined, { method: "PATCH", body: "{}" })); expect(response.status).toBe(status); expect(await response.text()).toBe(body);
    for (const [name, value] of Object.entries({ "www-authenticate": "Bearer", "retry-after": "5", "x-request-id": "req" })) expect(response.headers.get(name)).toBe(value);
  });
  it.each([204, 205, 304])("preserves bodyless status %i and ETag", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status, headers: { etag: '"v1"' } })));
    const response = await GET(request()); expect(response.status).toBe(status); expect(response.body).toBeNull(); expect(response.headers.get("etag")).toBe('"v1"');
  });
  it("supports HEAD and conditional headers", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(null, { headers: { "content-length": "99" } })); vi.stubGlobal("fetch", fetch);
    const response = await HEAD(request(undefined, { method: "HEAD", headers: { "if-none-match": '"v1"' } })); expect(response.body).toBeNull(); expect(response.headers.get("content-length")).toBe("99"); expect(fetch.mock.calls[0][1].headers.get("if-none-match")).toBe('"v1"');
  });
  it("preserves redirects without following them or replaying credentials", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 307, headers: { location: "https://untrusted.test/" } })); vi.stubGlobal("fetch", fetch);
    const response = await GET(request()); expect(response.status).toBe(307); expect(response.headers.get("location")).toBe("https://untrusted.test/"); expect(fetch).toHaveBeenCalledTimes(1); expect(fetch.mock.calls[0][1].redirect).toBe("manual");
  });
  it("strips hop-by-hop, cookie, CORS and decoded compression headers", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("decoded", { headers: { connection: "keep-alive, x-hop", "x-hop": "private", "set-cookie": "session=private", "access-control-allow-origin": "*", "content-encoding": "gzip", "content-length": "555" } })));
    const response = await GET(request()); for (const name of ["connection", "x-hop", "set-cookie", "access-control-allow-origin", "content-encoding", "content-length"]) expect(response.headers.has(name)).toBe(false);
    expect(response.headers.get("cache-control")).toBe("no-store"); expect(await response.text()).toBe("decoded");
  });
  it.each([{ origin: "https://untrusted.test" }, { origin: "null" }, { "sec-fetch-site": "cross-site" }, { "sec-fetch-site": "same-site" }] as Record<string, string>[])("blocks browser CSRF: %j", async (headers) => {
    const fetch = vi.fn(); vi.stubGlobal("fetch", fetch); const response = await POST(request(undefined, { method: "POST", headers })); expect(response.status).toBe(403); expect(fetch).not.toHaveBeenCalled();
  });
  it.each(["/api/other", "/api/v1/..%2Fadmin", "/api/v1/%xx"])("rejects invalid API paths: %s", async (path) => {
    const fetch = vi.fn(); vi.stubGlobal("fetch", fetch); expect((await GET(request(path))).status).toBeGreaterThanOrEqual(400); expect(fetch).not.toHaveBeenCalled();
  });
  it.each(["file:///tmp/secret", "http://user:secret@localhost:8001", "http://localhost:8001/admin", "invalid"])("fails closed for invalid upstream: %s", async (url) => {
    vi.stubEnv("QURYLYS_API_URL", url); const fetch = vi.fn(); vi.stubGlobal("fetch", fetch); expect((await GET(request())).status).toBe(503); expect(fetch).not.toHaveBeenCalled();
  });
  it("hides an invalid server credential instead of throwing a header error containing its value", async () => {
    vi.stubEnv("QURYLYS_API_TOKEN", "synthetic-secret\ninvalid"); const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
    const response = await GET(request()); expect(response.status).toBe(503); expect(await response.text()).not.toContain("synthetic-secret"); expect(fetch).not.toHaveBeenCalled();
  });
  it("propagates cancellation and hides internal error details", async () => {
    const controller = new AbortController(); const incoming = request(undefined, { signal: controller.signal });
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (_url, init) => { controller.abort(); expect(init.signal.aborted).toBe(true); throw new Error("synthetic-server-secret http://private.internal"); }));
    const response = await GET(incoming); expect(response.status).toBe(499); expect(await response.text()).not.toContain("synthetic-server-secret");
  });
  it("returns a generic non-cacheable 502 on connection failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("private details"))); const response = await GET(request()); expect(response.status).toBe(502); expect(await response.json()).toEqual({ status: 502, title: "API temporarily unavailable" });
  });
  it("answers preflight locally without granting cross-origin access", () => { const response = OPTIONS(); expect(response.status).toBe(204); expect(response.headers.has("access-control-allow-origin")).toBe(false); });
});
