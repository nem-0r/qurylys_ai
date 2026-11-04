import type { Finding, FindingStatus, FindingUserStatus } from "./api/types";
import { citationHref } from "./chat";
import { ru as defaultRu, type Dictionary } from "./i18n";

export const findingTransitions: Record<FindingStatus, readonly FindingUserStatus[]> = {
  open: ["confirmed", "dismissed"],
  confirmed: ["open", "dismissed"],
  dismissed: ["open", "confirmed"],
  resolved_by_correction: ["open"],
};

/** A comparison can cite several documents; never substitute the primary document ID. */
export function findingSources(finding: Pick<Finding, "evidence" | "document_id" | "affected_field_ids">, ru: Dictionary = defaultRu): { href: string; label: string }[] {
  const sources = new Map<string, string>();
  for (const evidence of finding.evidence) {
    const href = citationHref({ kind: "document", ref: "", ...evidence });
    if (href && !sources.has(href)) {
      sources.set(href, `${ru.validation.source} ${sources.size + 1} · ${ru.validation.page} ${evidence.page_no}`);
    }
  }
  if (!sources.size && finding.document_id) {
    const params = new URLSearchParams({ document: finding.document_id });
    if (finding.affected_field_ids[0]) params.set("field", finding.affected_field_ids[0]);
    sources.set(`/analyzer?${params}`, ru.validation.openDocument);
  }
  return Array.from(sources, ([href, label]) => ({ href, label }));
}
/** Shared per-project lock: a new run must not supersede a decision in flight. */
export const validationActionKey = (projectId: string) => ["validation-action", projectId];
export const findingActionKey = (projectId: string, id: string) => [...validationActionKey(projectId), "finding", id];
