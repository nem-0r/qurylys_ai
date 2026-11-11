"""Convert OCR words (pixels of the rendered image) into the TextBlock structures that the
text-layer path produces, so the contract rules run unchanged on OCR text.

Coordinates: pages are rendered in *displayed* orientation (``render_page`` applies /Rotate),
so a pixel box maps to displayed top-left-origin points by a pure scale of 72/dpi
(``pdf.bbox_pixels_to_points``). If the image was deskewed, boxes are first mapped back into
the un-rotated render with the transform chain (``BBoxMapper``: quarter turn + deskew).
"""

from __future__ import annotations

from qurylys.document_processing import pdf
from qurylys.document_processing.ocr.base import OcrLine, OcrPage
from qurylys.document_processing.ocr.preprocess import BBoxMapper


def _to_points(
    bbox: tuple[float, float, float, float], dpi: float, deskew: BBoxMapper | None
) -> pdf.BBox:
    if deskew is not None:
        bbox = deskew.to_original_bbox(bbox)
    x0, y0, x1, y1 = pdf.bbox_pixels_to_points(bbox, dpi)
    return (round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2))


def _union(boxes: list[pdf.BBox]) -> pdf.BBox:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def ocr_page_to_blocks(
    page: OcrPage, page_no: int, dpi: float, deskew: BBoxMapper | None = None
) -> list[pdf.TextBlock]:
    """One TextBlock per OCR block, one TextLine per OCR line, one TextSpan per WORD.

    ``PageText.from_blocks`` joins spans without separators, so each word span carries a
    trailing space except the last word of a line; evidence bboxes stay word-precise.
    """
    by_block: dict[int, list[OcrLine]] = {}
    for line in page.lines:
        by_block.setdefault(line.block_no, []).append(line)
    blocks: list[pdf.TextBlock] = []
    for block_no, lines in sorted(by_block.items()):
        block_id = f"p{page_no}-ocr-b{block_no}"
        out_lines: list[pdf.TextLine] = []
        for l_idx, line in enumerate(lines):
            line_id = f"{block_id}-l{l_idx}"
            spans: list[pdf.TextSpan] = []
            for w_idx, word in enumerate(line.words):
                last = w_idx == len(line.words) - 1
                spans.append(
                    pdf.TextSpan(
                        span_id=f"{line_id}-s{w_idx}",
                        text=word.text if last else word.text + " ",
                        bbox=_to_points(word.bbox, dpi, deskew),
                        font="ocr",
                        size=0.0,
                    )
                )
            out_lines.append(
                pdf.TextLine(
                    line_id=line_id,
                    text="".join(s.text for s in spans),
                    bbox=_union([s.bbox for s in spans]),
                    spans=spans,
                )
            )
        blocks.append(
            pdf.TextBlock(
                block_id=block_id,
                page_no=page_no,
                text="\n".join(ln.text for ln in out_lines),
                bbox=_union([ln.bbox for ln in out_lines]),
                lines=out_lines,
            )
        )
    return blocks
