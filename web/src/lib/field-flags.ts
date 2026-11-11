import type { ExtractedField } from "./api/types";
import type { BadgeTone } from "./status";
import type { Locale } from "./locale-store";

export type FieldFlagKind = "ocr_low_quality" | "amount_words_mismatch" | "ocr_tolerant_match";
export interface FieldFlagBadge { kind: FieldFlagKind; text: string; tone: BadgeTone }

const copy: Record<FieldFlagKind, { tone: BadgeTone; text: readonly [string, string] }> = {
  ocr_low_quality: { tone: "warning", text: ["Низкое качество скана — проверьте по оригиналу", "Сканердің сапасы төмен — төлнұсқамен тексеріңіз"] },
  amount_words_mismatch: { tone: "warning", text: ["Сумма прописью не совпадает с цифрами", "Жазбаша сома цифрлармен сәйкес келмейді"] },
  ocr_tolerant_match: { tone: "info", text: ["Найдено с учётом ошибок OCR", "OCR қателері ескеріліп табылды"] },
};
/** Review flags from extraction as localized badges. Order is stable; unknown flags are ignored. */
export function fieldFlagBadges(field: Pick<ExtractedField, "flags">, locale: Locale): FieldFlagBadge[] {
  const flags = field.flags ?? [];
  const kinds: FieldFlagKind[] = [];
  if (flags.includes("ocr_low_quality")) kinds.push("ocr_low_quality");
  if (flags.includes("amount_words_mismatch")) kinds.push("amount_words_mismatch");
  if (flags.includes("match:fuzzy") || flags.includes("match:folded")) kinds.push("ocr_tolerant_match");
  return kinds.map((kind) => ({ kind, tone: copy[kind].tone, text: copy[kind].text[locale === "kk" ? 1 : 0] }));
}
