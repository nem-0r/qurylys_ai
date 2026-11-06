import { ApiError, type Problem } from "./client";
import type { DocumentRecord, UploadResponse } from "./types";

export interface UploadProgress { loaded: number; total: number | null; percent: number | null }
export interface UploadOptions { onProgress: (progress: UploadProgress) => void }

/** The same-origin BFF keeps credentials on the server; XHR supplies byte progress. */
export function uploadPdf(projectId: string, file: File, kind: DocumentRecord["doc_type"], idempotencyKey: string, options: UploadOptions): Promise<UploadResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.upload.addEventListener("progress", (event) => {
      const total = event.lengthComputable && event.total > 0 ? event.total : null;
      options.onProgress({ loaded: event.loaded, total, percent: total === null ? null : Math.min(100, Math.round(event.loaded / total * 100)) });
    });
    xhr.addEventListener("error", () => reject(new Error("Upload connection failed")));
    xhr.addEventListener("timeout", () => reject(new Error("Upload timed out")));
    xhr.addEventListener("abort", () => reject(new Error("Upload interrupted")));
    xhr.addEventListener("load", () => {
      let body: unknown;
      try { body = JSON.parse(xhr.responseText); } catch { /* An HTML/empty upstream error is handled below. */ }
      if (xhr.status < 200 || xhr.status >= 300) {
        const problem = body && typeof body === "object" ? body as Partial<Problem> : {};
        reject(new ApiError(xhr.status, { ...problem, status: xhr.status, title: typeof problem.title === "string" ? problem.title : `API ${xhr.status}` }));
      } else if (body && typeof body === "object") {
        resolve(body as UploadResponse);
      } else {
        reject(new Error("Invalid upload response"));
      }
    });
    xhr.open("POST", `/api/v1/projects/${encodeURIComponent(projectId)}/documents`);
    xhr.withCredentials = true;
    xhr.timeout = 120_000;
    xhr.setRequestHeader("Idempotency-Key", idempotencyKey);
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", kind);
    xhr.send(form);
  });
}
