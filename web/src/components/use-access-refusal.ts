"use client";
import { useState } from "react";
import { hashKey, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";

/** A failed retry is not evidence that a previously refused snapshot is readable. */
export function useAccessRefusal(key: QueryKey, error: unknown, includeNotFound = true) {
  const client = useQueryClient();
  const identity = hashKey(key);
  const updates = client.getQueryState(key)?.dataUpdateCount ?? 0;
  const [refusal, setRefusal] = useState<{ identity: string; updates: number; error: ApiError } | null>(null);
  const refused = error instanceof ApiError &&
    ([401, 403].includes(error.status) || (includeNotFound && error.status === 404));
  // Derive during render so cached content cannot flash before an effect runs.
  // Use the success counter: timestamps may be equal for reads in the same ms.
  if (refused) {
    if (refusal?.identity !== identity || refusal.updates !== updates || refusal.error !== error) {
      setRefusal({ identity, updates, error });
    }
    return error;
  }
  if (refusal && (refusal.identity !== identity || updates > refusal.updates)) {
    setRefusal(null);
    return null;
  }
  return refusal?.error ?? null;
}
