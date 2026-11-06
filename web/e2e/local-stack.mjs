/** Shared by Playwright and the explicit HTTP/jsdom fallback. Never target a remote stack. */
/** @param {Record<string, string | undefined>} env */
export function localStack(env = process.env) {
  const port = env.QURYLYS_E2E_PORT || "3120";
  if (!/^\d+$/.test(port) || Number(port) < 1024 || Number(port) > 65535 || ["8000", "8001"].includes(port)) {
    throw new Error("QURYLYS_E2E_PORT must be an unprivileged frontend port, separate from the API");
  }
  const upstream = new URL(env.QURYLYS_API_URL || "http://localhost:8001");
  // Test-only escape hatch for an owned scripted-model API. The ordinary
  // development API stays on 8001 and must not be restarted for a fixture.
  const isolated = env.QURYLYS_E2E_ALLOW_ISOLATED_API === "true" && upstream.port === "8002";
  if (upstream.protocol !== "http:" || !["localhost", "127.0.0.1", "[::1]"].includes(upstream.hostname) || (upstream.port !== "8001" && !isolated) || upstream.pathname !== "/" || upstream.search || upstream.hash || upstream.username || upstream.password || port === upstream.port) {
    throw new Error("E2E requires the real local backend on http://localhost:8001");
  }
  return { port, baseURL: `http://127.0.0.1:${port}`, upstream: upstream.origin };
}
