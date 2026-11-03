"""Preprocessing: Otsu, deskew angle recovery, inverse mapping of boxes."""

from __future__ import annotations

import numpy as np
import pytest

from qurylys.document_processing.ocr.preprocess import (
    binarize,
    decode_gray,
    encode_png,
    estimate_skew,
    otsu_threshold,
    preprocess,
    rotate,
)


def text_like_page(w: int = 900, h: int = 1200, seed: int = 1) -> np.ndarray:
    """White page with ~30 'text lines' made of random short dark word-blocks."""
    rng = np.random.default_rng(seed)
    img = np.full((h, w), 255, dtype=np.uint8)
    for row in range(60, h - 60, 36):
        x = 60
        while x < w - 120:
            ww = int(rng.integers(20, 70))
            img[row : row + 14, x : x + ww] = 0
            x += ww + int(rng.integers(8, 18))
    return img


def test_otsu_separates_two_levels() -> None:
    img = np.concatenate([np.full(500, 30, np.uint8), np.full(500, 220, np.uint8)])
    t = otsu_threshold(img.reshape(10, 100))
    assert 30 <= t < 220
    b = binarize(img.reshape(10, 100))
    assert set(np.unique(b)) == {0, 255}
    assert (b[:5] == 0).all() and (b[5:] == 255).all()


def test_otsu_constant_image_does_not_crash() -> None:
    assert 0 <= otsu_threshold(np.full((5, 5), 200, np.uint8)) <= 255


@pytest.mark.parametrize("applied", [-3.0, -1.5, 0.0, 1.5, 4.0])
def test_estimate_skew_recovers_known_angle(applied: float) -> None:
    level = text_like_page()
    skewed, _ = rotate(level, applied)
    # rotating content by +a makes baselines ascend to the right, i.e. skew == -a
    assert estimate_skew(skewed) == pytest.approx(-applied, abs=0.25)


def test_deskew_levels_the_page() -> None:
    skewed, _ = rotate(text_like_page(), 2.0)
    fixed, _ = rotate(skewed, estimate_skew(skewed))
    assert abs(estimate_skew(fixed)) <= 0.2


def test_blank_page_has_zero_skew() -> None:
    assert estimate_skew(np.full((300, 300), 255, np.uint8)) == 0.0


def test_deskew_box_mapping_roundtrip() -> None:
    """A box located in the deskewed image maps back onto the same ink in the original."""
    level = text_like_page()
    skewed, _ = rotate(level, 2.0)
    fixed, dk = rotate(skewed, estimate_skew(skewed))
    assert dk.angle_deg == pytest.approx(-2.0, abs=0.25) or abs(dk.angle_deg) > 1.0
    ys, xs = np.nonzero(fixed == 0)
    hits = 0
    for i in range(0, len(xs), max(1, len(xs) // 400)):
        ox, oy = dk.to_original_point(float(xs[i]), float(ys[i]))
        patch = skewed[max(0, round(oy) - 1) : round(oy) + 2, max(0, round(ox) - 1) : round(ox) + 2]
        hits += int((patch == 0).any())
    assert hits / len(range(0, len(xs), max(1, len(xs) // 400))) > 0.97
    x0, y0, x1, y1 = dk.to_original_bbox((100.0, 200.0, 200.0, 230.0))
    assert x1 - x0 >= 100 and y1 - y0 >= 30  # AABB of a rotated box never shrinks


def test_preprocess_applies_deskew_only_above_threshold() -> None:
    level = text_like_page()
    out = preprocess(encode_png(level))
    assert out.deskew is None and out.skew_deg == pytest.approx(0.0, abs=0.25)
    skewed, _ = rotate(level, 1.5)
    out = preprocess(encode_png(skewed))
    assert out.deskew is not None and out.skew_deg == pytest.approx(-1.5, abs=0.25)
    out = preprocess(encode_png(skewed), deskew=False, binarize_image=True)
    assert out.deskew is None and out.binarized
    assert set(np.unique(decode_gray(out.png))) <= {0, 255}


def test_png_roundtrip_gray() -> None:
    img = text_like_page(100, 80)
    assert (decode_gray(encode_png(img)) == img).all()
