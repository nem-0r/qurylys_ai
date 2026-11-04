import type { ExtractedField } from "./api/types";
import { scalePdfBbox } from "./bbox";
/** Source navigation and provenance cues must agree on a usable location. */
export function locatedFieldEvidence(field: Pick<ExtractedField, "evidence_status" | "evidence">) {
  if (field.evidence_status !== "located") return undefined;
  return field.evidence.find((e) => {
    try {
      if (!Number.isInteger(e.page_no) || e.page_no < 1) return false;
      scalePdfBbox(e.bbox, e.page_width, e.page_height, e.page_width);
      return true;
    } catch { return false; }
  });
}
