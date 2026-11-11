"""Image preprocessing for OCR, numpy + PyMuPDF only (no OpenCV/Pillow dependency).

* grayscale: Tesseract's LSTM works on luminance; colour only adds bytes.
* Otsu binarization (optional): Tesseract applies its own Otsu internally, so explicit
  binarization is OFF by default in the pipeline and kept for noisy scans where a global
  threshold we control is preferable. See docs/OCR_BENCHMARK.md for the measured effect.
* deskew by projection-profile search: for a candidate angle we rotate the *coordinates* of the
  foreground pixels (cheap, no image resampling) and score how "peaky" the horizontal row
  histogram is. Text lines that are level produce a few very dense rows and many empty rows, so
  the sum of squared row counts is maximal at the true skew. Search is +-10 deg coarse-to-fine
  (1 deg, then 0.1, then 0.05 steps); an estimate whose profile gain over the unrotated page
  is below ``MIN_GAIN`` is rejected (returns 0.0). Quarter turns are a different problem and are
  handled by ``orientation.py`` before skew estimation.
  Chosen over Hough/FFT because it needs only numpy, is deterministic and is accurate to
  ~0.05 deg on text pages. It is unreliable on pages without text lines (photos, stamps only),
  so deskew is applied only when |angle| >= ``MIN_APPLY_DEG``.
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pymupdf
from numpy.typing import NDArray

from qurylys.document_processing.ocr.base import PixelBBox

pymupdf.TOOLS.mupdf_display_errors(False)

Gray = NDArray[np.uint8]
MAX_SKEW_DEG = 10.0
MIN_APPLY_DEG = 0.3
MIN_GAIN = 1.03  # best/zero-angle profile score; below this the estimate is noise
_MAX_POINTS = 300_000


def decode_gray(png: bytes) -> Gray:
    pix = pymupdf.Pixmap(png)
    if pix.alpha:
        pix = pymupdf.Pixmap(pix, 0)
    if pix.colorspace is not None and pix.colorspace.n != 1:
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return np.ascontiguousarray(arr[:, :, 0])


def encode_png(gray: Gray) -> bytes:
    h, w = gray.shape
    pix = pymupdf.Pixmap(pymupdf.csGRAY, w, h, np.ascontiguousarray(gray).tobytes(), False)
    return bytes(pix.tobytes("png"))


def otsu_threshold(gray: Gray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    if total == 0:
        return 128
    levels = np.arange(256, dtype=np.float64)
    w0 = np.cumsum(hist)
    w1 = total - w0
    m0 = np.cumsum(hist * levels)
    mt = m0[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        mu0 = m0 / w0
        mu1 = (mt - m0) / w1
        between = w0 * w1 * (mu0 - mu1) ** 2
    between = np.nan_to_num(between)
    return int(np.argmax(between))


def binarize(gray: Gray) -> Gray:
    t = otsu_threshold(gray)
    return np.where(gray > t, 255, 0).astype(np.uint8)


def _foreground_points(gray: Gray) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    mask = gray <= otsu_threshold(gray)
    ys, xs = np.nonzero(mask)
    if len(xs) > _MAX_POINTS:
        idx = np.linspace(0, len(xs) - 1, _MAX_POINTS).astype(np.int64)
        ys, xs = ys[idx], xs[idx]
    h, w = gray.shape
    return xs.astype(np.float64) - w / 2.0, ys.astype(np.float64) - h / 2.0


def _profile_score(xs: NDArray[np.float64], ys: NDArray[np.float64], deg: float) -> float:
    r = math.radians(deg)
    yp = ys * math.cos(r) - xs * math.sin(r)
    counts = np.bincount((yp - yp.min()).astype(np.int64))
    return float(np.sum(counts.astype(np.float64) ** 2))


def estimate_skew(gray: Gray, max_deg: float = MAX_SKEW_DEG) -> float:
    """Skew angle in degrees; positive = text baselines descend to the right (clockwise in
    image coordinates). Returns 0.0 for (almost) blank pages or when the best angle does not
    beat the unrotated profile by ``MIN_GAIN``. Rotating the content by this angle with
    ``rotate`` levels it. Coarse (1 deg) -> medium (0.1 deg) -> fine (0.05 deg)."""
    xs, ys = _foreground_points(gray)
    if len(xs) < 100:
        return 0.0

    def score(a: float) -> float:
        return _profile_score(xs, ys, a)

    coarse = np.arange(-max_deg, max_deg + 1e-9, 1.0)
    best = float(max(coarse, key=lambda a: score(float(a))))
    mid = np.arange(best - 1.0, best + 1.0 + 1e-9, 0.1)
    best = float(max(mid, key=lambda a: score(float(a))))
    fine = np.arange(best - 0.1, best + 0.1 + 1e-9, 0.05)
    best = float(max(fine, key=lambda a: score(float(a))))
    best = max(-max_deg, min(max_deg, best))
    base = score(0.0)
    if base > 0 and score(best) / base < MIN_GAIN:
        return 0.0
    return round(best, 3)


class BBoxMapper(Protocol):
    """Maps a pixel box of a transformed image back to the previous (original) image."""

    def to_original_bbox(self, bbox: PixelBBox) -> PixelBBox: ...


@dataclass(frozen=True)
class Deskew:
    """Rotation applied by ``rotate``; maps boxes in the rotated image back to the original."""

    angle_deg: float
    width: int
    height: int

    def to_original_point(self, x: float, y: float) -> tuple[float, float]:
        r = math.radians(self.angle_deg)
        c, s = math.cos(r), math.sin(r)
        cx, cy = self.width / 2.0, self.height / 2.0
        dx, dy = x - cx, y - cy
        return cx + c * dx - s * dy, cy + s * dx + c * dy

    def to_original_bbox(self, bbox: PixelBBox) -> PixelBBox:
        x0, y0, x1, y1 = bbox
        pts = [self.to_original_point(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))


def rotate(gray: Gray, angle_deg: float, fill: int = 255) -> tuple[Gray, Deskew]:
    """Rotate content by ``angle_deg`` (see ``estimate_skew``) about the image centre, keeping
    the canvas size. Nearest-neighbour, processed in row chunks to bound memory."""
    h, w = gray.shape
    r = math.radians(angle_deg)
    c, s = math.cos(r), math.sin(r)
    out = np.full_like(gray, fill)
    xo = np.arange(w, dtype=np.float32) - w / 2.0
    chunk = max(1, 4_000_000 // max(w, 1))
    for y0 in range(0, h, chunk):
        y1 = min(h, y0 + chunk)
        yo = (np.arange(y0, y1, dtype=np.float32) - h / 2.0)[:, None]
        xs = np.rint(c * xo[None, :] - s * yo + w / 2.0).astype(np.int32)
        ys = np.rint(s * xo[None, :] + c * yo + h / 2.0).astype(np.int32)
        ok = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        block = out[y0:y1]
        block[ok] = gray[ys[ok], xs[ok]]
    return out, Deskew(angle_deg, w, h)


@dataclass(frozen=True)
class Preprocessed:
    png: bytes
    skew_deg: float  # estimated (0.0 if not estimated)
    deskew: Deskew | None  # set only when a rotation was applied
    binarized: bool


def preprocess(png: bytes, *, deskew: bool = True, binarize_image: bool = False) -> Preprocessed:
    gray = decode_gray(png)
    skew = 0.0
    dk: Deskew | None = None
    if deskew:
        skew = estimate_skew(gray)
        if abs(skew) >= MIN_APPLY_DEG:
            gray, dk = rotate(gray, skew)
    if binarize_image:
        gray = binarize(gray)
    return Preprocessed(png=encode_png(gray), skew_deg=skew, deskew=dk, binarized=binarize_image)
