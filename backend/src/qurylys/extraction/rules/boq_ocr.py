"""Provenance and quality flags for BoQ lines read from OCR word boxes (scanned pages).

Every line of an OCR page gets ``method="ocr"`` and the flag ``source:ocr``. A line whose
quantity / unit price / total cell holds an OCR word below the confidence threshold also gets
``ocr_low_confidence``. Engine confidence is uncalibrated (Tesseract 0..100): the flag means
"verify against the scan", not "probably wrong". The cell bboxes are the unions of the OCR word
boxes, so words are matched by centre point; nothing is moved or invented.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Protocol

from qurylys.extraction.rules.boq import BoqLineRecord

SOURCE_OCR_FLAG = "source:ocr"
LOW_CONFIDENCE_FLAG = "ocr_low_confidence"
DEFAULT_LOW_CONFIDENCE = 70.0
NUMERIC_CELL_ROLES = ("quantity", "unit_price", "line_total")


class WordBox(Protocol):
    """Structural type of an OCR word box (``document_processing.ocr.boxes.WordBox``); this
    module is pure and must not import the document_processing package."""

    @property
    def bbox(self) -> tuple[float, float, float, float]: ...
    @property
    def confidence(self) -> float | None: ...


def _inside(w: WordBox, bbox: Sequence[float]) -> bool:
    cx = (w.bbox[0] + w.bbox[2]) / 2
    cy = (w.bbox[1] + w.bbox[3]) / 2
    return bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3]


def mark_ocr_lines(
    lines: Sequence[BoqLineRecord],
    boxes: Mapping[int, Sequence[WordBox]],
    *,
    threshold: float = DEFAULT_LOW_CONFIDENCE,
) -> list[BoqLineRecord]:
    out: list[BoqLineRecord] = []
    for ln in lines:
        page_boxes = boxes.get(ln.page_no)
        if page_boxes is None:
            out.append(ln)
            continue
        flags = [SOURCE_OCR_FLAG]
        for role in NUMERIC_CELL_ROLES:
            cell = ln.cells.get(role)
            if cell is None or cell.bbox is None or cell.page_no != ln.page_no:
                continue
            confs = [
                w.confidence
                for w in page_boxes
                if w.confidence is not None and _inside(w, cell.bbox)
            ]
            if confs and min(confs) < threshold:
                flags.append(LOW_CONFIDENCE_FLAG)
                break
        out.append(replace(ln, method="ocr", flags=tuple(dict.fromkeys((*ln.flags, *flags)))))
    return out
