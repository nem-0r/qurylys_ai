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
export function warningText(warning: string): string {
  const [code, ...rest] = warning.split(":");
  const detail = rest.join(":");
  const labels: Record<string, string> = {
    ungrounded_numbers: "Непроверенные числа — не подтверждены источниками",
    unknown_citation_ref: "Неизвестные ссылки на источники",
    document_contains_instruction_like_text:
      "В документе найден текст, похожий на инструкции модели. Проверьте источник",
    answer_without_citations: "Ответ не содержит ссылок на источники",
    empty_answer: "Модель вернула пустой ответ",
    timeout: "Превышено время ответа",
    tool_arguments_invalid: "Некорректные аргументы инструментов",
    max_iterations_reached: "Достигнут лимит шагов",
    synthetic_data: "Синтетические данные: модель и инструменты не вызывались",
  };
  return `${labels[code] ?? code}${detail ? `: ${detail}` : ""}`;
}
/** Defense in depth for providers that include private reasoning tags in answer text. */
export function publicAnswer(text: string): string {
  return text
    .replace(/<(think|analysis|reasoning)\b[^>]*>[\s\S]*?(?:<\/\1\s*>|$)/gi, "")
    .trim();
}
