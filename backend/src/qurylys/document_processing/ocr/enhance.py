"""Image enhancement for degraded scans, numpy only (deterministic, no OpenCV/scipy).

* ``normalize_background``: divide by a paper-level estimate (block means -> grey dilation that
  removes text strokes -> box blur -> bilinear upsample). Fixes shadows and illumination
  gradients that defeat one global threshold.
* ``sauvola``: local-mean/std adaptive binarisation computed with integral images in row bands
  (bounded memory).
* ``median3``: 3x3 median via a 19-exchange sorting network (impulse / salt-and-pepper noise).
* ``analyze``: cheap image statistics (isolated-pixel density, noise sigma, background
  non-uniformity) used to choose which variant to try FIRST; the winner is still chosen by the
  OCR quality score, never by these statistics alone.
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Gray = NDArray[np.uint8]

_BLOCK = 8
_BAND = 256


def _block_mean(gray: Gray, f: int) -> NDArray[np.float32]:
    h, w = gray.shape
    hh, ww = -(-h // f), -(-w // f)
    pad = np.pad(gray, ((0, hh * f - h), (0, ww * f - w)), mode="edge").astype(np.float32)
    return pad.reshape(hh, f, ww, f).mean(axis=(1, 3))


def _sliding_max(a: NDArray[np.float32], k: int) -> NDArray[np.float32]:
    """Separable grey dilation with a k x k window (edge-replicated)."""
    r = k // 2
    out = a
    for axis in (0, 1):
        padw = [(0, 0), (0, 0)]
        padw[axis] = (r, r)
        p = np.pad(out, padw, mode="edge")
        n = out.shape[axis]
        acc = p[tuple(slice(0, n) if i == axis else slice(None) for i in range(2))]
        for d in range(1, k):
            sl = [slice(None), slice(None)]
            sl[axis] = slice(d, d + n)
            v = p[tuple(sl)]
            acc = np.maximum(acc, v)
        out = acc
    return out


def _box_blur_small(a: NDArray[np.float32], k: int) -> NDArray[np.float32]:
    r = k // 2
    out = a
    for axis in (0, 1):
        padw = [(0, 0), (0, 0)]
        padw[axis] = (r, r)
        p = np.pad(out, padw, mode="edge")
        c = np.cumsum(p, axis=axis, dtype=np.float64)
        zero_shape = list(c.shape)
        zero_shape[axis] = 1
        c = np.concatenate([np.zeros(zero_shape), c], axis=axis)
        n = out.shape[axis]
        hi = np.take(c, np.arange(k, k + n), axis=axis)
        lo = np.take(c, np.arange(0, n), axis=axis)
        out = ((hi - lo) / k).astype(np.float32)
    return out


def _upsample(a: NDArray[np.float32], h: int, w: int, f: int) -> NDArray[np.float32]:
    """Bilinear upsample of block-grid values (centres at (i + 0.5) * f) to h x w."""
    ys = np.clip((np.arange(h) + 0.5) / f - 0.5, 0, a.shape[0] - 1)
    xs = np.clip((np.arange(w) + 0.5) / f - 0.5, 0, a.shape[1] - 1)
    y0 = np.floor(ys).astype(np.int64)
    x0 = np.floor(xs).astype(np.int64)
    y1 = np.minimum(y0 + 1, a.shape[0] - 1)
    x1 = np.minimum(x0 + 1, a.shape[1] - 1)
    wy = (ys - y0).astype(np.float32)[:, None]
    wx = (xs - x0).astype(np.float32)[None, :]
    top = a[y0][:, x0] * (1 - wx) + a[y0][:, x1] * wx
    bot = a[y1][:, x0] * (1 - wx) + a[y1][:, x1] * wx
    return top * (1 - wy) + bot * wy


def background_estimate(gray: Gray) -> NDArray[np.float32]:
    """Paper-level estimate at full resolution (float32, 0..255)."""
    h, w = gray.shape
    small = _block_mean(gray, _BLOCK)
    # window of 9 blocks (72 px at 300 dpi = 6 mm) is wider than any text stroke or letter
    bg = _sliding_max(small, 9)
    bg = _box_blur_small(bg, 5)
    return _upsample(bg, h, w, _BLOCK)


def normalize_background(gray: Gray) -> Gray:
    """gray / background * 255, clipped. Uniform pages are returned almost unchanged."""
    bg = background_estimate(gray)
    out = np.empty_like(gray)
    for y0 in range(0, gray.shape[0], 512):
        sl = slice(y0, y0 + 512)
        out[sl] = np.clip(gray[sl].astype(np.float32) / np.maximum(bg[sl], 1.0) * 255.0, 0, 255)
    return out


def _box_sums(
    img: NDArray[np.float32], k: int, y0: int, y1: int
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Sum and sum of squares over k x k windows for output rows [y0, y1), edge-padded."""
    h, w = img.shape
    r = k // 2
    rows = np.clip(np.arange(y0 - r, y1 + r), 0, h - 1)
    band = np.pad(img[rows], ((0, 0), (r, r)), mode="edge").astype(np.float64)
    res = []
    for arr in (band, band * band):
        c = np.cumsum(np.cumsum(arr, axis=0), axis=1)
        c = np.pad(c, ((1, 0), (1, 0)))
        n_r, n_c = y1 - y0, w
        s = (
            c[k : k + n_r, k : k + n_c]
            - c[0:n_r, k : k + n_c]
            - c[k : k + n_r, 0:n_c]
            + c[0:n_r, 0:n_c]
        )
        res.append(s)
    return res[0], res[1]


def sauvola(gray: Gray, window: int = 41, k: float = 0.2, r_dyn: float = 128.0) -> Gray:
    """Sauvola threshold T = m * (1 + k * (s / R - 1)); returns 0 (ink) / 255 (paper)."""
    window |= 1
    img = gray.astype(np.float32)
    out = np.empty_like(gray)
    area = float(window * window)
    for y0 in range(0, gray.shape[0], _BAND):
        y1 = min(gray.shape[0], y0 + _BAND)
        s1, s2 = _box_sums(img, window, y0, y1)
        mean = s1 / area
        std = np.sqrt(np.maximum(s2 / area - mean * mean, 0.0))
        thr = mean * (1.0 + k * (std / r_dyn - 1.0))
        out[y0:y1] = np.where(gray[y0:y1] > thr, 255, 0)
    return out


def _cx(a: Gray, b: Gray) -> tuple[Gray, Gray]:
    return np.minimum(a, b), np.maximum(a, b)


def median3(gray: Gray) -> Gray:
    """3x3 median (edge-replicated) with the 19-exchange network for 9 values."""
    h, w = gray.shape
    out = np.empty_like(gray)
    pad = np.pad(gray, 1, mode="edge")
    pairs = [
        (1, 2), (4, 5), (7, 8), (0, 1), (3, 4), (6, 7), (1, 2), (4, 5), (7, 8),
        (0, 3), (5, 8), (4, 7), (3, 6), (1, 4), (2, 5), (4, 7), (4, 2), (6, 4), (4, 2),
    ]  # fmt: skip
    for y0 in range(0, h, _BAND):
        y1 = min(h, y0 + _BAND)
        p = [pad[y0 + dy : y1 + dy, dx : dx + w] for dy in range(3) for dx in range(3)]
        for i, j in pairs:
            p[i], p[j] = _cx(p[i], p[j])
        out[y0:y1] = p[4]
    return out


@dataclass(frozen=True)
class ImageStats:
    iso_density: float  # isolated ink pixels / all pixels (Otsu mask, 4-neighbourhood)
    noise_sigma: float  # Immerkaer noise estimate on a central crop (grey levels)
    bg_nonuniformity: float  # (max - min) of the smoothed paper level / its median
    ink_fraction: float


def _otsu(gray: Gray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    if total == 0:
        return 128
    lv = np.arange(256, dtype=np.float64)
    w0 = np.cumsum(hist)
    w1 = total - w0
    m0 = np.cumsum(hist * lv)
    with np.errstate(divide="ignore", invalid="ignore"):
        between = w0 * w1 * (m0 / w0 - (m0[-1] - m0) / w1) ** 2
    return int(np.argmax(np.nan_to_num(between)))


def ink_pixels(gray: Gray) -> float:
    """Number of ink pixels (Otsu mask) of the image as it is sent to OCR."""
    return float((gray <= _otsu(gray)).sum())


def analyze(gray: Gray) -> ImageStats:
    h, w = gray.shape
    mask = gray <= _otsu(gray)
    ink = float(mask.mean())
    m = np.pad(mask, 1)
    nb = m[:-2, 1:-1] | m[2:, 1:-1] | m[1:-1, :-2] | m[1:-1, 2:]
    iso = float((mask & ~nb).sum()) / float(h * w)
    cy, cx = h // 2, w // 2
    crop = gray[max(0, cy - 512) : cy + 512, max(0, cx - 512) : cx + 512].astype(np.float32)
    if min(crop.shape) >= 8:
        c = crop
        lap = (
            c[:-2, :-2] - 2 * c[:-2, 1:-1] + c[:-2, 2:]
            - 2 * c[1:-1, :-2] + 4 * c[1:-1, 1:-1] - 2 * c[1:-1, 2:]
            + c[2:, :-2] - 2 * c[2:, 1:-1] + c[2:, 2:]
        )  # fmt: skip
        sigma = float(np.median(np.abs(lap)) / 0.6745 * np.sqrt(np.pi / 2.0) / 6.0)
    else:
        sigma = 0.0
    bg = _box_blur_small(_sliding_max(_block_mean(gray, _BLOCK), 9), 5)
    med = float(np.median(bg))
    nonuni = float((bg.max() - bg.min()) / med) if med > 0 else 0.0
    return ImageStats(iso, sigma, nonuni, ink)
