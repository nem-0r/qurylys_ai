import type { Dictionary } from "./i18n";
import { canonicalCondition } from "./enum-copy";

/** Interface enums use localized copy, including a safe fallback for new API values.
 * Own-property checks reject values such as constructor and __proto__.
 */
export function enumLabel(labels: Readonly<Record<string, string>>, value: string | null | undefined, fallback: string): string {
  return value != null && Object.hasOwn(labels, value) ? labels[value] : fallback;
}

export function callLabel(value: string | null, t: Dictionary): string {
  if (value === null) return t.ui.noOutcome;
  return enumLabel({ pending: t.ui.callPending, started: t.ui.callStarted, terminal: t.ui.callTerminal,
    ok: t.ui.callOk, invalid_json: t.ui.callInvalidJson, schema_error: t.ui.callSchemaError,
    infra_failure: t.ui.callInfraFailure, model_failure: t.ui.callModelFailure }, value, t.ui.unknownResult);
}
export function conditionLabel(value: string, t: Dictionary): string {
  return enumLabel(t.enums.conditions, canonicalCondition(value), t.ui.unknownCondition);
}
export function reviewReasonLabel(value: string, t: Dictionary): string {
  return enumLabel({ wrong_value: t.ui.wrongValue, ocr_error: t.ui.ocrError, wrong_field: t.ui.wrongField,
    formatting: t.ui.formatting, other: t.ui.other }, value, t.ui.unknownReason);
}
