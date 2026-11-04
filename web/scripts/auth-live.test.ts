import { API_URL } from "./live-transport";
/** Synthetic-only real HTTP smoke plus isolated production ASGI auth checks. */
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { expect, it } from "vitest";
import { api, USE_MOCKS } from "../src/lib/api/client";
import { researchApi } from "../src/lib/api/research";

it("uploads and downloads identical synthetic bytes on 8001, checks CORS and protected ASGI routes", async () => {
  expect(USE_MOCKS).toBe(false);
  expect(API_URL).toBe("http://localhost:8001");
  const project = await api.createProject({ name: "Web auth smoke (synthetic)", description: "Local synthetic auth/original transport smoke", allow_hosted_llm: false });
  const bytes = await readFile(new URL("../public/demo-contract.pdf", import.meta.url));
  const upload = await api.upload(project.id, new File([bytes], "synthetic-auth-smoke.pdf", { type: "application/pdf" }), "contract");
  const document = await api.document(upload.document_id);
  const original = await api.original(document);
  expect(original.type).toBe("application/pdf");
  const sha = (data: Uint8Array) => createHash("sha256").update(data).digest("hex");
  expect(sha(new Uint8Array(await original.arrayBuffer()))).toBe(sha(bytes));
  expect(document.sha256).toBe(sha(bytes));
  await researchApi.experiments();
  const preflight = await fetch(`${API_URL}/api/v1/projects`, {
    method: "OPTIONS", headers: { Origin: "http://localhost:3101", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization,content-type" },
  });
  expect(preflight.status).toBe(200);
  expect(preflight.headers.get("access-control-allow-origin")).toBe("http://localhost:3101");
  expect(preflight.headers.get("access-control-allow-headers")?.toLowerCase()).toContain("authorization");

  // Enable a synthetic token only in this isolated Python process. The shared
  // HTTP server, its settings, and all backend source files remain untouched.
  const code = [
    "import hashlib, json, sys",
    "from pydantic import SecretStr",
    "from fastapi.testclient import TestClient",
    "from qurylys.api.main import app",
    "from qurylys.core.config import get_settings",
    "get_settings().api_token = SecretStr('synthetic-auth-smoke-token')",
    "paths = ['/api/v1/projects', '/api/v1/research/experiments', '/api/v1/documents/' + sys.argv[1] + '/file']",
    "result = []",
    "with TestClient(app) as client:",
    "    for path in paths:",
    "        missing = client.get(path)",
    "        wrong = client.get(path, headers={'Authorization': 'Bearer incorrect-synthetic-token'})",
    "        valid = client.get(path, headers={'Authorization': 'Bearer synthetic-auth-smoke-token'})",
    "        row = {'path': path, 'missing': missing.status_code, 'wrong': wrong.status_code, 'valid': valid.status_code, 'challenge': missing.headers.get('www-authenticate')}",
    "        if path.endswith('/file'): row['sha256'] = hashlib.sha256(valid.content).hexdigest()",
    "        result.append(row)",
    "print(json.dumps(result))",
  ].join("\n");
  const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
  const { stdout } = await promisify(execFile)(`${backend}.venv/bin/python`, ["-B", "-c", code, document.id], {
    cwd: backend, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" }, timeout: 25_000,
  });
  const protectedChecks: { path: string; missing: number; wrong: number; valid: number; challenge: string; sha256?: string }[] = JSON.parse(stdout);
  expect(protectedChecks).toHaveLength(3);
  for (const row of protectedChecks) {
    expect(row).toMatchObject({ missing: 401, wrong: 401, valid: 200, challenge: "Bearer" });
  }
  expect(protectedChecks[2].sha256).toBe(sha(bytes));
  const artifact = { project_id: project.id, document_id: document.id, sha256: sha(bytes), http: "localhost:8001 project/upload/original + research list + Authorization CORS", protected_asgi: protectedChecks, note: "Token enforcement exercised with production app in isolated TestClient; shared HTTP server configuration unchanged. No model calls or worker completion asserted." };
  const directory = new URL("../.smoke/", import.meta.url);
  await mkdir(directory, { recursive: true });
  await writeFile(new URL("auth-api-smoke.json", directory), JSON.stringify(artifact, null, 2));
  console.info(JSON.stringify(artifact));
});
