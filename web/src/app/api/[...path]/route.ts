/** Server-only BFF: credentials and the fixed upstream never enter client modules. */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const requestHeaders = [
  "accept", "content-type", "range", "if-range", "if-none-match",
  "if-modified-since", "if-match", "if-unmodified-since", "idempotency-key", "x-request-id",
];
const hopHeaders = [
  "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
  "te", "trailer", "transfer-encoding", "upgrade",
];
function problem(status: number, title: string) {
  return Response.json({ status, title }, {
    status, headers: { "Content-Type": "application/problem+json", "Cache-Control": "no-store" },
  });
}

async function proxy(request: Request): Promise<Response> {
  const incoming = new URL(request.url);
  // This BFF grants the local UI the server's shared identity. Block browser CSRF
  // (including multipart uploads) rather than treating backend CORS as protection.
  // Next can canonicalize request.url to localhost even when the browser uses
  // 127.0.0.1. Host retains the actual HTTP authority; never trust X-Forwarded-Host.
  let browserOrigin = incoming.origin;
  const host = request.headers.get("host");
  if (host) {
    try {
      // A TLS edge (e.g. Caddy) terminates HTTPS before the HTTP Next server.
      // Only the scheme comes from forwarding metadata; the authority is Host.
      const forwarded = request.headers.get("x-forwarded-proto");
      const protocol = forwarded === "https" || forwarded === "http" ? `${forwarded}:` : incoming.protocol;
      const authority = new URL(`${protocol}//${host}`);
      if (authority.username || authority.password || authority.pathname !== "/" || authority.search || authority.hash) return problem(403, "Invalid request host");
      browserOrigin = authority.origin;
    } catch { return problem(403, "Invalid request host"); }
  }
  const origin = request.headers.get("origin");
  const site = request.headers.get("sec-fetch-site");
  if ((origin && origin !== browserOrigin) || (site && site !== "same-origin" && site !== "none")) {
    return problem(403, "Same-origin requests required");
  }
  if (!incoming.pathname.startsWith("/api/v1/")) return problem(404, "API route not found");
  try {
    const segments = decodeURIComponent(incoming.pathname).replaceAll("\\", "/").split("/");
    if (segments.some((segment) => segment === "." || segment === "..")) return problem(400, "Invalid API path");
  } catch {
    return problem(400, "Invalid API path");
  }

  let upstream: URL;
  try {
    const configured = new URL(process.env.QURYLYS_API_URL || "http://localhost:8001");
    if (!["http:", "https:"].includes(configured.protocol) || configured.username || configured.password ||
      configured.pathname !== "/" || configured.search || configured.hash) throw new Error("Invalid upstream");
    upstream = new URL(incoming.pathname + incoming.search, configured.origin);
  } catch {
    return problem(503, "API proxy configuration unavailable");
  }
  const headers = new Headers();
  for (const name of requestHeaders) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  // Fetch decodes compressed bodies. Request identity to preserve PDF byte ranges
  // and Content-Length; handle a misbehaving compressed upstream below as well.
  headers.set("accept-encoding", "identity");
  const token = process.env.QURYLYS_API_TOKEN;
  try {
    if (token) headers.set("authorization", `Bearer ${token}`);
  } catch {
    // Header validation errors can include the invalid value. Keep secrets out
    // of Next's development error response and logs even for bad configuration.
    return problem(503, "API proxy configuration unavailable");
  }
  try {
    const init: RequestInit & { duplex?: "half" } = {
      method: request.method, headers, signal: request.signal,
      redirect: "manual", cache: "no-store",
    };
    if (request.method !== "GET" && request.method !== "HEAD" && request.body) {
      init.body = request.body;
      init.duplex = "half";
    }
    const response = await fetch(upstream, init);
    const outgoing = new Headers(response.headers);
    const connectionHeaders = outgoing.get("connection")?.split(",").map((name) => name.trim()) ?? [];
    for (const name of [...hopHeaders, ...connectionHeaders, "set-cookie"]) outgoing.delete(name);
    for (const name of [...outgoing.keys()]) {
      if (name.startsWith("access-control-")) outgoing.delete(name);
    }
    if (outgoing.has("content-encoding") && outgoing.get("content-encoding") !== "identity") {
      outgoing.delete("content-encoding");
      outgoing.delete("content-length");
    }
    outgoing.set("cache-control", "no-store");
    const bodyless = request.method === "HEAD" || [204, 205, 304].includes(response.status);
    return new Response(bodyless ? null : response.body, {
      status: response.status, statusText: response.statusText, headers: outgoing,
    });
  } catch {
    // Never return fetch errors/URLs/headers, which can contain server secrets.
    return problem(request.signal.aborted ? 499 : 502, request.signal.aborted ? "Request cancelled" : "API temporarily unavailable");
  }
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE, proxy as HEAD };
export function OPTIONS() {
  return new Response(null, { status: 204, headers: { Allow: "GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS", "Cache-Control": "no-store" } });
}
