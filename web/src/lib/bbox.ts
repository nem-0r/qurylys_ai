/** Backend evidence is top-left, already rotated, and expressed in PDF points. */
export type PdfBbox = readonly [number, number, number, number];

export interface PdfEvidence {
  page: number;
  bbox: PdfBbox;
  pageWidth: number;
  pageHeight: number;
}

export interface HighlightRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** CSS pixels, independent of the canvas backing-store/device-pixel ratio. */
export function scalePdfBbox(
  bbox: PdfBbox,
  pageWidth: number,
  pageHeight: number,
  renderedWidth: number,
): HighlightRect {
  const [x0, y0, x1, y1] = bbox;
  if (
    bbox.length !== 4 ||
    ![...bbox, pageWidth, pageHeight, renderedWidth].every(Number.isFinite) ||
    pageWidth <= 0 ||
    pageHeight <= 0 ||
    renderedWidth <= 0 ||
    x0 < 0 ||
    y0 < 0 ||
    x1 > pageWidth ||
    y1 > pageHeight ||
    x1 <= x0 ||
    y1 <= y0
  ) {
    throw new RangeError("Invalid PDF evidence geometry");
  }
  const scale = renderedWidth / pageWidth;
  return {
    left: x0 * scale,
    top: y0 * scale,
    width: (x1 - x0) * scale,
    height: (y1 - y0) * scale,
  };
}
