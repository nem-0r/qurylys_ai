"""Page orientation (0/90/180/270) before OCR, and the coordinate maps back to the original page.

Detection, in order:
1. Tesseract OSD (``--psm 0``) on a 2x downscaled page when the engine offers
   ``detect_orientation`` (needs ``osd.traineddata``; a local copy of the system file is enough).
   Accepted only above ``OSD_MIN_CONFIDENCE``.
2. Deterministic fallback (no OSD / too little text): OCR a small, downscaled crop at each of the
   four rotations and pick the rotation with the most dictionary hits (``quality.dictionary_hits``).
   Bounded: 4 small OCR calls; the winner needs a margin over the runner-up, else 0 is kept.

``rotate_quarter`` turns the image clockwise by 0/90/180/270; ``QuarterTurn`` maps boxes of the
turned image back into the ORIGINAL image so evidence stays correct. ``ChainMap`` composes it with
the deskew map (deskew is estimated on the already turned image).
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from qurylys.document_processing.ocr.base import OcrEngine, OcrError, PixelBBox
from qurylys.document_processing.ocr.enhance import ImageStats
from qurylys.document_processing.ocr.preprocess import BBoxMapper, Gray, encode_png
from qurylys.document_processing.ocr.quality import dictionary_hits

OSD_MIN_CONFIDENCE = 2.0
FALLBACK_MIN_MARGIN = 1.5  # winner needs this many times the runner-up's hits (and >= MIN_HITS)
FALLBACK_MIN_HITS = 4
UPRIGHT_ACCEPT_HITS = 12  # hits at 0 deg that settle the question without trying the others
_OSD_SCALE = 2
_FALLBACK_LONG_SIDE = 1100


@dataclass(frozen=True)
class QuarterTurn:
    """Clockwise turn of ``deg_cw`` (0/90/180/270) applied to an image of the ORIGINAL size
    ``width`` x ``height``; maps boxes of the turned image back to the original."""

    deg_cw: int
    width: int
    height: int

    def to_original_point(self, x: float, y: float) -> tuple[float, float]:
        w, h = float(self.width), float(self.height)
        if self.deg_cw == 90:
            return y, h - x
        if self.deg_cw == 180:
            return w - x, h - y
        if self.deg_cw == 270:
            return w - y, x
        return x, y

    def to_original_bbox(self, bbox: PixelBBox) -> PixelBBox:
        x0, y0, x1, y1 = bbox
        pts = [self.to_original_point(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True)
class ChainMap:
    """Boxes are mapped through ``steps`` in order (last applied transform first)."""

    steps: tuple[BBoxMapper, ...]

    def to_original_bbox(self, bbox: PixelBBox) -> PixelBBox:
        for step in self.steps:
            bbox = step.to_original_bbox(bbox)
        return bbox


def rotate_quarter(gray: Gray, deg_cw: int) -> Gray:
    """Turn the image clockwise by 0/90/180/270 degrees (exact, lossless)."""
    if deg_cw % 90 != 0:
        raise ValueError("deg_cw must be a multiple of 90")
    return np.ascontiguousarray(np.rot90(gray, k=-(deg_cw // 90) % 4))


def downscale(gray: Gray, f: int) -> Gray:
    if f <= 1:
        return gray
    h, w = gray.shape
    hh, ww = h // f, w // f
    if hh < 1 or ww < 1:
        return gray
    block = gray[: hh * f, : ww * f].reshape(hh, f, ww, f).mean(axis=(1, 3))
    return block.astype(np.uint8)


@dataclass(frozen=True)
class OrientationResult:
    deg_cw: int  # rotation to apply clockwise to make the page upright
    method: str  # osd | dictionary | none
    confidence: float | None  # OSD confidence, or dictionary-hit margin; None for "none"
    note: str = ""


def parse_osd(text: str) -> tuple[int, float] | None:
    """``Rotate: N`` (clockwise degrees to make upright) and ``Orientation confidence: C``."""
    rot: int | None = None
    conf: float | None = None
    for raw in text.splitlines():
        key, _, val = raw.partition(":")
        key, val = key.strip().lower(), val.strip()
        try:
            if key == "rotate":
                rot = int(val)
            elif key == "orientation confidence":
                conf = float(val)
        except ValueError:
            return None
    if rot is None or conf is None or rot not in (0, 90, 180, 270):
        return None
    return rot, conf


def _fallback_crop(gray: Gray) -> Gray:
    """Central band of the page, downscaled so its long side is about 1100 px. A band is used
    (not the whole page) to keep the four OCR calls cheap."""
    h, w = gray.shape
    f = max(1, round(max(h, w) / _FALLBACK_LONG_SIDE))
    small = downscale(gray, f)
    sh, sw = small.shape
    return small[sh // 8 : sh * 7 // 8, sw // 12 : sw * 11 // 12]


def detect_by_dictionary(gray: Gray, engine: OcrEngine, langs: Sequence[str]) -> OrientationResult:
    crop = _fallback_crop(gray)
    hits: dict[int, int] = {}
    for deg in (0, 90, 180, 270):
        try:
            page = engine.recognize(encode_png(rotate_quarter(crop, deg)), list(langs))
        except OcrError:
            continue
        hits[deg] = dictionary_hits([w.text for w in page.words])
        if deg == 0 and hits[0] >= UPRIGHT_ACCEPT_HITS:
            return OrientationResult(0, "dictionary", float(hits[0]), f"hits {hits}")
    if not hits:
        return OrientationResult(0, "none", None, "dictionary fallback: OCR failed")
    best = max(hits, key=lambda d: (hits[d], d == 0))
    if hits[best] == 0:
        return OrientationResult(0, "none", None, f"no dictionary hits {hits}")
    others = [v for d, v in hits.items() if d != best]
    runner = max(others) if others else 0
    if best != 0 and (
        hits[best] < FALLBACK_MIN_HITS or hits[best] < FALLBACK_MIN_MARGIN * max(runner, 1)
    ):
        return OrientationResult(0, "none", None, f"dictionary hits ambiguous {hits}")
    return OrientationResult(best, "dictionary", float(hits[best]), f"hits {hits}")


def detect_orientation_osd(
    gray: Gray, engine: OcrEngine, stats: ImageStats | None = None
) -> OrientationResult | None:
    """Confident OSD verdict, ``none``-method result for a blank page, or None when OSD is not
    available / not confident (the caller may then use ``detect_by_dictionary``)."""
    if stats is not None and stats.ink_fraction < 0.0005:
        return OrientationResult(0, "none", None, "blank page")
    osd = getattr(engine, "detect_orientation", None)
    if not callable(osd):
        return None
    try:
        raw = osd(encode_png(downscale(gray, _OSD_SCALE)))
    except OcrError:
        return None
    parsed = parse_osd(raw) if isinstance(raw, str) else None
    if parsed is not None and parsed[1] >= OSD_MIN_CONFIDENCE:
        return OrientationResult(parsed[0], "osd", parsed[1])
    return None


def detect_orientation(
    gray: Gray, engine: OcrEngine, langs: Sequence[str], stats: ImageStats | None = None
) -> OrientationResult:
    """Clockwise rotation that makes the page upright: OSD, else the dictionary fallback.
    Never raises for OCR problems."""
    found = detect_orientation_osd(gray, engine, stats)
    return found if found is not None else detect_by_dictionary(gray, engine, langs)
