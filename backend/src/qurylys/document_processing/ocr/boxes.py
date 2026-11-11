"""OCR word boxes in displayed PDF points, with the engine confidence kept per word.

The table extractor works from word geometry (``tables.extract.Word``). For a scanned page the
words come from the OCR engine instead of the text layer; this module converts them exactly
like ``convert.ocr_page_to_blocks`` does (pixels -> points, optional deskew mapping), so the
evidence boxes of table cells are the OCR word boxes and nothing is invented.
"""

# ruff: noqa: RUF001
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from qurylys.document_processing.ocr.base import OcrPage
from qurylys.document_processing.ocr.convert import _to_points
from qurylys.document_processing.ocr.preprocess import BBoxMapper


class OcrWordBox(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    bbox: tuple[float, float, float, float]  # displayed PDF points, top-left origin
    confidence: float | None  # engine-native 0..100, UNCALIBRATED; None = no score


# Table rulings read as characters ("|", "¦", "_____"): not words, and they split real cells.
_RULING_TOKEN = re.compile(r"^[|¦!\\/_\-–—=\[\]{}()~.,:;'`\u2018\u201a\u201c]{1,6}$")


def is_ruling_token(text: str) -> bool:
    t = text.strip()
    return bool(t) and bool(_RULING_TOKEN.match(t)) and not t.isalnum() and t not in ("-", "–")


def ocr_page_to_word_boxes(
    page: OcrPage, dpi: float, deskew: BBoxMapper | None = None
) -> list[OcrWordBox]:
    return [
        OcrWordBox(text=w.text, bbox=_to_points(w.bbox, dpi, deskew), confidence=w.confidence)
        for w in page.words
        if not is_ruling_token(w.text)
    ]
