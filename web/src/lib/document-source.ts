import { api } from "./api/client";
import type { DocumentRecord } from "./api/types";

/** One authenticated download supplies both PDF.js and the original-file link. */
export function connectDocumentSource(
  document: Pick<DocumentRecord, "id" | "file_url">,
  ready: (url: string) => void,
  failed: (error: Error) => void,
): () => void {
  const controller = new AbortController();
  let disposed = false;
  let url: string | undefined;
  void api.original(document, controller.signal).then((blob) => {
    if (disposed) return;
    url = URL.createObjectURL(blob);
    ready(url);
  }).catch((error: unknown) => {
    if (!disposed) failed(error instanceof Error ? error : new Error(String(error)));
  });
  return () => {
    if (disposed) return;
    disposed = true;
    controller.abort();
    if (url) URL.revokeObjectURL(url);
  };
}
