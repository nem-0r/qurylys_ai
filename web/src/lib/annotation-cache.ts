import type { QueryClient } from "@tanstack/react-query";
import type { ScoreRun } from "./api/annotation-types";

/** Match the API's created_at DESC, id DESC ordering, including PG microseconds.
 * A delayed POST receipt must not replace a newer snapshot already read by GET.
 */
export function mergeAcknowledgedScore(current: ScoreRun[] = [], run: ScoreRun): ScoreRun[] {
  if (current.some((item) => item.id === run.id)) return current;
  const timestamp = (value: string) => new Date(value).toISOString().slice(0, 19)
    + (value.match(/\.(\d+)/)?.[1] ?? "").padEnd(6, "0");
  return [...current, run].sort((a, b) => timestamp(b.created_at).localeCompare(timestamp(a.created_at)) || b.id.localeCompare(a.id));
}

/** Refresh live label-derived views; stored score runs remain immutable snapshots. */
export async function invalidateAnnotationPublication(client: QueryClient, taskId: string) {
  await Promise.all([
    client.invalidateQueries({ queryKey: ["annotation-tasks"] }),
    client.invalidateQueries({ queryKey: ["annotation-task", taskId] }),
    client.invalidateQueries({ queryKey: ["annotation-disputes", taskId] }),
    client.invalidateQueries({ queryKey: ["annotation-agreement", taskId] }),
  ]);
}
