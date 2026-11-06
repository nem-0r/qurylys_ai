import { ru as defaultRu, type Dictionary } from "./i18n";
import { enumLabel } from "./enum-label";
import { ApiError } from "./api/client";
import type { Citation } from "./api/chat-types";
import type { DocumentPage } from "./api/types";
import { scalePdfBbox, type PdfBbox, type PdfEvidence } from "./bbox";

export interface CitationLocation {
  page?: number;
  bbox?: PdfBbox;
}
function validPage(page: number | null | undefined): page is number {
  return typeof page === "number" && Number.isSafeInteger(page) && page > 0;
}
function validBbox(
  bbox: number[] | null | undefined,
): bbox is [number, number, number, number] {
  return (
    !!bbox &&
    bbox.length === 4 &&
    bbox.every(Number.isFinite) &&
    bbox[0] >= 0 &&
    bbox[1] >= 0 &&
    bbox[2] > bbox[0] &&
    bbox[3] > bbox[1]
  );
}
export function citationHref(citation: Citation): string | undefined {
  if (citation.kind !== "document" || !citation.document_id) return;
  const params = new URLSearchParams({ document: citation.document_id });
  if (validPage(citation.page_no)) {
    params.set("page", String(citation.page_no));
    if (validBbox(citation.bbox)) params.set("bbox", citation.bbox.join(","));
  }
  return `/analyzer?${params}`;
}
export function citationLocation(
  params: Pick<URLSearchParams, "get">,
): CitationLocation {
  const page = Number(params.get("page"));
  if (!validPage(page)) return {};
  const raw = params.get("bbox");
  const bbox = raw
    ?.split(",")
    .map((part) => (part.trim() ? Number(part) : NaN));
  return { page, ...(validBbox(bbox) ? { bbox } : {}) };
}
/** Citations omit dimensions. Use page metadata, never assume A4 or normalized coordinates. */
export function citationEvidence(
  location: CitationLocation,
  pages: DocumentPage[] = [],
): PdfEvidence | undefined {
  const page = pages.find((p) => p.page_no === location.page);
  if (!page || !location.bbox) return;
  try {
    scalePdfBbox(location.bbox, page.width, page.height, page.width);
    return {
      page: page.page_no,
      bbox: location.bbox,
      pageWidth: page.width,
      pageHeight: page.height,
    };
  } catch {
    return;
  }
}

export function chatErrorKind(
  error: unknown,
): "setup" | "budget" | "unavailable" | "other" {
  if (!(error instanceof ApiError)) return "other";
  const slug = error.problem.type?.split("/").pop();
  if (error.status === 503 && slug === "model-not-configured") return "setup";
  if (error.status === 429 && slug === "budget-exceeded") return "budget";
  if (error.status === 503 && slug === "model-unavailable")
    return "unavailable";
  return "other";
}
const extraWarningLabels: Record<string, { ru: string; kk: string }> = {
  grounding_retry: { ru: "Ответ повторно запрошен для проверки по источникам", kk: "Дереккөздер бойынша тексеру үшін жауап қайта сұралды" },
  no_tool_evidence: { ru: "Инструменты не вернули подтверждающих данных", kk: "Құралдар растайтын деректерді қайтармады" },
  tool_name_as_citation: { ru: "Модель указала имя инструмента вместо ссылки на источник", kk: "Модель дереккөзге сілтеменің орнына құрал атауын көрсетті" },
};
export function warningText(warning: string, ru: Dictionary = defaultRu, locale?: "ru" | "kk"): string {
  const [code, ...rest] = warning.split(":");
  const detail = rest.join(":");
  const labels: Record<string, string> = ru.chatWarnings;
  const language = locale ?? (ru.assistant.seconds === defaultRu.assistant.seconds ? "ru" : "kk");
  const label = extraWarningLabels[code]?.[language] ?? enumLabel(labels, code, ru.ui.unknownWarning);
  return `${label}${detail ? `: ${detail}` : ""}`;
}
/** Defense in depth for providers that include private reasoning tags in answer text. */
export function publicAnswer(text: string): string {
  return text
    .replace(/<(think|analysis|reasoning)\b[^>]*>[\s\S]*?(?:<\/\1\s*>|$)/gi, "")
    .trim();
}
