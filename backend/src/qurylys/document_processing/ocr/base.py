"""OCR engine protocol and result types.

Contract:
* ``bbox`` values are in PIXELS of the exact image passed to ``recognize`` (top-left origin).
  Converting to PDF points is the caller's job (``pdf.bbox_pixels_to_points``).
* ``confidence`` is the engine-native word score (Tesseract: 0..100). It is UNCALIBRATED: it is
  not a probability and must not be compared across engines or shown to users as "accuracy".
  ``None`` means the engine gave no score.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

PixelBBox = tuple[float, float, float, float]


class OcrError(Exception):
    """Base class for OCR failures."""

    error_type = "ocr_error"


class OcrUnavailableError(OcrError):
    """Engine binary or language data is missing."""

    error_type = "ocr_unavailable"


class OcrTimeoutError(OcrError):
    error_type = "ocr_timeout"


class OcrFailedError(OcrError):
    """Engine ran but returned a non-zero status or unparseable output."""

    error_type = "ocr_failed"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class OcrWord(_Frozen):
    text: str
    confidence: float | None  # engine-native, uncalibrated (see module docstring)
    bbox: PixelBBox
    block_no: int = 0
    par_no: int = 0
    line_no: int = 0


class OcrLine(_Frozen):
    text: str
    confidence: float | None  # mean of word confidences, uncalibrated
    bbox: PixelBBox
    words: list[OcrWord]
    block_no: int = 0


class OcrPage(_Frozen):
    width_px: int
    height_px: int
    engine: str
    languages: list[str]
    words: list[OcrWord]
    lines: list[OcrLine]

    @property
    def text(self) -> str:
        return "\n".join(ln.text for ln in self.lines)


@runtime_checkable
class OcrEngine(Protocol):
    name: str

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        """Recognize text in a PNG. ``langs`` are ISO codes ("kk", "ru", "en") or the engine's
        own codes. Raises ``OcrError`` subclasses; never returns partial garbage silently."""
        ...
