"use client";
import { useEffect, useState } from "react";
import type { DocumentRecord } from "@/lib/api/types";
import { connectDocumentSource } from "@/lib/document-source";

type Source = { url: string; error?: never } | { error: Error; url?: never };

export function useDocumentSource(document?: DocumentRecord) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ key: string; source: Source }>();
  const id = document?.id;
  const fileUrl = document?.file_url;
  // Include the URL for demo uploads, whose originals live in browser memory.
  const key = JSON.stringify([id, fileUrl, attempt]);
  useEffect(() => {
    if (!id) return;
    return connectDocumentSource(
      { id, file_url: fileUrl },
      (url) => setResult({ key, source: { url } }),
      (error) => setResult({ key, source: { error } }),
    );
  }, [id, fileUrl, key]);
  return {
    source: result?.key === key ? result.source : undefined,
    retry: () => setAttempt((value) => value + 1),
  };
}
