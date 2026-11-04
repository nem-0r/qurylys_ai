/** Node-only adapter for opt-in backend smokes; not a browser/BFF check. */
export const API_URL = (process.env.QURYLYS_API_URL || "http://localhost:8001").replace(/\/$/, "");
const nativeFetch = globalThis.fetch;
globalThis.fetch = (input: string | URL | Request, init?: RequestInit) => {
  if (typeof input === "string" && input.startsWith("/api/v1/")) {
    const headers = new Headers(init?.headers);
    if (process.env.QURYLYS_API_TOKEN) headers.set("authorization", `Bearer ${process.env.QURYLYS_API_TOKEN}`);
    return nativeFetch(`${API_URL}${input}`, { ...init, headers });
  }
  return nativeFetch(input, init);
};
