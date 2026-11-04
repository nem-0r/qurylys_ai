import { createServer } from "node:http";
import { once } from "node:events";
import type { AddressInfo } from "node:net";
import { afterEach, expect, it, vi } from "vitest";
import { GET, POST } from "./route";

afterEach(() => { vi.unstubAllEnvs(); });
it("streams through a real HTTP upstream that requires the server credential", async () => {
  const seen: { method: string; auth?: string; bytes: number }[] = [];
  const original = Buffer.from("%PDF-synthetic-local-fixture");
  const server = createServer(async (req, res) => {
    const parts = []; for await (const chunk of req) parts.push(Buffer.from(chunk));
    const body = Buffer.concat(parts);
    seen.push({ method: req.method!, auth: req.headers.authorization, bytes: body.length });
    if (req.headers.authorization !== "Bearer synthetic-http-secret") {
      res.writeHead(401, { "www-authenticate": "Bearer" }); res.end(); return;
    }
    if (req.method === "POST") {
      expect(req.headers["idempotency-key"]).toBe("selection-key");
      expect(req.headers["content-type"]).toMatch(/^multipart\/form-data; boundary=/);
      expect(body.toString()).toContain("%PDF-synthetic");
      res.writeHead(202, { location: "/api/v1/jobs/job", "content-type": "application/json", "x-request-id": "upload-request" }); res.end('{"job_id":"job"}'); return;
    }
    expect(req.headers.range).toBe("bytes=0-3"); expect(req.headers["if-range"]).toBe('"version-1"');
    res.writeHead(206, { "content-type": "application/pdf", "content-length": "4", "content-range": `bytes 0-3/${original.length}`, "accept-ranges": "bytes", etag: '"version-1"' });
    res.write(original.subarray(0, 2)); res.end(original.subarray(2, 4));
  });
  server.listen(0, "127.0.0.1"); await once(server, "listening");
  vi.stubEnv("QURYLYS_API_URL", `http://127.0.0.1:${(server.address() as AddressInfo).port}`);
  vi.stubEnv("QURYLYS_API_TOKEN", "synthetic-http-secret");
  try {
    const body = new FormData(); body.append("file", new File(["%PDF-synthetic"], "synthetic.pdf"));
    const uploaded = await POST(new Request("http://localhost:3101/api/v1/projects/p/documents", { method: "POST", body, headers: { "idempotency-key": "selection-key", authorization: "Bearer ignored-client" } }));
    expect(uploaded.status).toBe(202); expect(uploaded.headers.get("location")).toBe("/api/v1/jobs/job"); expect(await uploaded.json()).toEqual({ job_id: "job" });
    const downloaded = await GET(new Request("http://localhost:3101/api/v1/documents/d/file", { headers: { range: "bytes=0-3", "if-range": '"version-1"' } }));
    expect(downloaded.status).toBe(206); expect(downloaded.headers.get("content-length")).toBe("4"); expect(await downloaded.text()).toBe("%PDF");
    expect(seen).toHaveLength(2); expect(seen.every((row) => row.auth === "Bearer synthetic-http-secret")).toBe(true); expect(seen[0].bytes).toBeGreaterThan(13);
  } finally { server.closeAllConnections(); await new Promise<void>((resolve, reject) => server.close((error) => error ? reject(error) : resolve())); }
});
