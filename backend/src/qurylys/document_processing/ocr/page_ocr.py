"""OCR of one page with orientation detection, preprocessing variants and a quality gate.

Flow: decode -> image statistics -> orientation (0/90/180/270) -> up to ``max_variants``
preprocessing variants, tried in an order chosen from the image statistics (noisy -> denoise
first, uneven illumination -> background normalisation first, otherwise the plain deskewed page
as before). Each variant is OCRed and scored (``quality.score_page``); the first variant that
reaches ``GOOD_SCORE`` wins, otherwise the best score wins. A page whose best score stays below
``LOW_QUALITY_SCORE`` is flagged ``low_quality``; text is never invented or repaired.

Bounded time: a per-page budget limits how many variants run and caps every later OCR call's
timeout; the document deadline is honoured too.

Coordinates: word boxes returned in ``OcrPageResult.page`` are pixels of the image that was OCRed;
``mapper`` maps them back to the ORIGINAL rendered page (deskew then quarter turn).
"""

# mypy: disable-error-code="no-untyped-call,no-any-return"
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from qurylys.document_processing.ocr.base import (
    OcrEngine,
    OcrError,
    OcrPage,
    OcrTimeoutError,
    OcrUnavailableError,
)
from qurylys.document_processing.ocr.enhance import (
    ImageStats,
    analyze,
    ink_pixels,
    median3,
    normalize_background,
    sauvola,
)
from qurylys.document_processing.ocr.orientation import (
    ChainMap,
    OrientationResult,
    QuarterTurn,
    detect_by_dictionary,
    detect_orientation_osd,
    rotate_quarter,
)
from qurylys.document_processing.ocr.preprocess import (
    MIN_APPLY_DEG,
    BBoxMapper,
    Gray,
    binarize,
    decode_gray,
    encode_png,
    estimate_skew,
    rotate,
)
from qurylys.document_processing.ocr.quality import (
    GOOD_SCORE,
    LOW_QUALITY_SCORE,
    PageQuality,
    score_page,
)

PAGE_BUDGET_S = 25.0  # all variants of one page (orientation + OCR calls)
MAX_VARIANTS = 3
ISO_NOISY = 0.0004  # isolated ink pixels / pixels
SIGMA_NOISY = 18.0  # Immerkaer sigma (grey levels); gauss s15 measures ~8, s30 ~15, s50 ~25
BG_UNEVEN = 0.12  # (max - min) / median of the paper level


@dataclass(frozen=True)
class VariantTrial:
    variant: str
    score: float
    seconds: float
    skew_deg: float
    error: str | None = None


@dataclass
class OcrPageResult:
    page: OcrPage
    mapper: BBoxMapper | None
    rotation_deg: int
    skew_deg: float
    variant: str
    quality: PageQuality
    low_quality: bool
    orientation: OrientationResult
    trials: list[VariantTrial] = field(default_factory=list)

    def metadata(self) -> dict[str, object]:
        return {
            "rotation_deg": self.rotation_deg,
            "orientation_method": self.orientation.method,
            "orientation_confidence": self.orientation.confidence,
            "skew_deg": self.skew_deg,
            "variant": self.variant,
            "quality": self.quality.as_dict(),
            "low_quality": self.low_quality,
            "trials": [
                {"variant": t.variant, "score": t.score, "seconds": t.seconds, "error": t.error}
                for t in self.trials
            ],
        }


_Transform = Callable[[Gray], Gray]
_VARIANTS: dict[str, _Transform] = {
    "base": lambda g: g,
    "bgnorm": normalize_background,
    "sauvola": sauvola,
    "denoise": median3,
    "denoise_bgnorm": lambda g: normalize_background(median3(g)),
}


def plan_variants(stats: ImageStats, max_variants: int = MAX_VARIANTS) -> list[str]:
    """Order of preprocessing variants. Impulse/heavy noise is detected by statistics and
    denoised FIRST (the quality score cannot see a corrupted digit, and plain OCR of a heavily
    noisy page is slow). Uneven background is NOT a first choice by itself: a grey scanner
    surround looks like a shadow to the statistic, and normalisation can drop small glyphs
    such as the numero sign (measured). The plain page goes first and the quality gate (ink per
    recognised character) escalates to background normalisation when the page is really shadowed."""
    noisy = stats.iso_density > ISO_NOISY or stats.noise_sigma > SIGMA_NOISY
    uneven = stats.bg_nonuniformity > BG_UNEVEN
    plan: list[str] = []
    if noisy and uneven:
        plan.append("denoise_bgnorm")
    elif noisy:
        plan.append("denoise")
    plan += ["base", "bgnorm", "denoise", "sauvola"]
    return list(dict.fromkeys(plan))[:max_variants]


def _recognize(
    engine: OcrEngine, png: bytes, langs: Sequence[str], timeout_s: float | None
) -> OcrPage:
    bound = getattr(engine, "with_timeout", None)
    if timeout_s is not None and callable(bound):
        return bound(timeout_s).recognize(png, list(langs))
    return engine.recognize(png, list(langs))


@dataclass
class _Best:
    page: OcrPage
    mapper: BBoxMapper | None
    variant: str
    skew: float
    quality: PageQuality


def ocr_page_best(
    png: bytes,
    engine: OcrEngine,
    langs: Sequence[str],
    *,
    deskew: bool = True,
    binarize_image: bool = False,
    detect_rotation: bool = True,
    max_variants: int = MAX_VARIANTS,
    page_budget_s: float = PAGE_BUDGET_S,
    deadline: float | None = None,
) -> OcrPageResult:
    """``deadline`` is a ``time.monotonic()`` value for the whole document.

    Orientation: engine OSD first (cheap, upfront). Without a confident OSD verdict the page is
    OCRed upright first; only when that result misses ``GOOD_SCORE`` the dictionary fallback is
    asked for a rotation, and the rotated attempt competes by quality score."""
    t_start = time.monotonic()
    page_end = t_start + page_budget_s
    if deadline is not None:
        page_end = min(page_end, deadline)
    gray = decode_gray(png)
    orig_h, orig_w = gray.shape
    stats = analyze(gray)
    trials: list[VariantTrial] = []
    errors: list[OcrError] = []

    def run_variants(deg_cw: int, limit: int) -> _Best | None:
        oriented = rotate_quarter(gray, deg_cw) if deg_cw else gray
        quarter = QuarterTurn(deg_cw, orig_w, orig_h) if deg_cw else None
        best: _Best | None = None
        for name in plan_variants(stats, limit):
            t0 = time.monotonic()
            if trials and t0 >= page_end:
                break
            try:
                img = _VARIANTS[name](oriented)
                skew = 0.0
                deskew_map: BBoxMapper | None = None
                if deskew:
                    skew = estimate_skew(img)
                    if abs(skew) >= MIN_APPLY_DEG:
                        img, deskew_map = rotate(img, skew)
                if binarize_image and name == "base":
                    img = binarize(img)
                ink_px = ink_pixels(img)
                page = _recognize(engine, encode_png(img), langs, max(5.0, page_end - t0))
            except OcrUnavailableError:
                raise
            except OcrError as exc:  # timeout included: this variant is skipped
                errors.append(exc)
                trials.append(
                    VariantTrial(name, 0.0, round(time.monotonic() - t0, 2), 0.0, str(exc))
                )
                continue
            q = score_page(
                [w.text for w in page.words],
                [w.confidence for w in page.words],
                page.width_px,
                page.height_px,
                ink_px,
            )
            label = name if not deg_cw else f"{name}@{deg_cw}"
            trials.append(VariantTrial(label, q.score, round(time.monotonic() - t0, 2), skew))
            steps = tuple(m for m in (deskew_map, quarter) if m is not None)
            if best is None or q.score > best.quality.score:
                best = _Best(page, ChainMap(steps) if steps else None, name, skew, q)
            if q.score >= GOOD_SCORE:
                break
        return best

    orient = OrientationResult(0, "none", None, "disabled")
    osd_verdict: OrientationResult | None = None
    if detect_rotation:
        osd_verdict = detect_orientation_osd(gray, engine, stats)
        if osd_verdict is not None:
            orient = osd_verdict
    best = run_variants(orient.deg_cw, max_variants)

    blank = stats.ink_fraction < 0.0005
    if (
        detect_rotation
        and osd_verdict is None
        and not blank
        and (best is None or best.quality.score < GOOD_SCORE)
        and time.monotonic() < page_end
    ):
        fallback = detect_by_dictionary(gray, engine, langs)
        if fallback.deg_cw != 0:
            alt = run_variants(fallback.deg_cw, min(max_variants, 2))
            if alt is not None and (best is None or alt.quality.score > best.quality.score):
                best, orient = alt, fallback
        elif best is not None:
            orient = fallback
    if best is None:
        raise errors[-1] if errors else OcrTimeoutError("no variant produced OCR output")
    return OcrPageResult(
        page=best.page,
        mapper=best.mapper,
        rotation_deg=orient.deg_cw,
        skew_deg=best.skew,
        variant=best.variant,
        quality=best.quality,
        low_quality=(best.quality.score < LOW_QUALITY_SCORE)
        and not (best.quality.n_chars == 0 and blank),
        orientation=orient,
        trials=trials,
    )
