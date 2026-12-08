"use client";
import { useQueryClient, type QueryKey } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";

type Refusal = { updates: number; error: ApiError };
// Route unmounts must not restore refused cached snapshots. Query objects scope
// the latch to its client and cache lifetime; removed queries can be collected.
// Keep the optional 404 policy independent per observer.
const refusals = new WeakMap<object, Map<boolean, Refusal>>();

/** A failed retry is not evidence that a previously refused snapshot is readable. */
export function useAccessRefusal(key: QueryKey, error: unknown, includeNotFound = true) {
  const client = useQueryClient();
  const query = client.getQueryCache().find({ queryKey: key, exact: true });
  const updates = query?.state.dataUpdateCount ?? 0;
  const refused = error instanceof ApiError &&
    ([401, 403].includes(error.status) || (includeNotFound && error.status === 404));
  // Derive during render so cached content cannot flash before an effect runs.
  // Use the success counter: timestamps may be equal for reads in the same ms.
  if (refused) {
    if (query) {
      let policies = refusals.get(query);
      if (!policies) { policies = new Map(); refusals.set(query, policies); }
      const refusal = { updates, error };
      policies.set(true, refusal);
      if (error.status !== 404) policies.set(false, refusal);
    }
    return error;
  }
  const policies = query && refusals.get(query);
  const refusal = policies?.get(includeNotFound);
  if (refusal && updates > refusal.updates) {
    policies?.delete(includeNotFound);
    return null;
  }
  return refusal?.error ?? null;
}
