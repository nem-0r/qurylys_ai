"""Experimental raster-shape candidates; never an identity or document-level absence verdict.

Only chromatic annular contours and elongated oscillating non-text strokes are proposed.
Grayscale seals and many legitimate marks are outside this deliberately narrow heuristic.
Run the native PDF entry point in the supervised isolation worker.
"""

# pymupdf is untyped (same convention as pdf.py)
# mypy: disable-error-code="no-untyped-call"

import math
import re
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

METHOD_VERSION = "presence-shapes-1-experimental"
MAX_PAGES = 4
MAX_PAGE_PIXELS = 750_000
MAX_TOTAL_PIXELS = MAX_PAGES * MAX_PAGE_PIXELS
MAX_REGIONS_PER_PAGE = 6
MAX_TEXT_BLOCKS = 2000
MAX_DIMENSION = 1200
WALL_SECONDS = 10
CELL = 3
_DATE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b")


def _components(mask: Any, deadline: float) -> list[tuple[int, int, int, int]]:
    height, width = mask.shape
    padded = np.zeros((math.ceil(height / CELL) * CELL, math.ceil(width / CELL) * CELL), dtype=bool)
    padded[:height, :width] = mask
    cells = padded.reshape(padded.shape[0] // CELL, CELL, padded.shape[1] // CELL, CELL).any(
        axis=(1, 3)
    )
    rows, columns = cells.shape
    boxes = []
    for start in np.flatnonzero(cells):
        if time.monotonic() > deadline:
            raise TimeoutError
        sy, sx = divmod(int(start), columns)
        if not cells[sy, sx]:
            continue
        queue = deque([(sy, sx)])
        cells[sy, sx] = False
        x0 = x1 = sx
        y0 = y1 = sy
        count = 0
        while queue:
            y, x = queue.popleft()
            count += 1
            if count % 2048 == 0 and time.monotonic() > deadline:
                raise TimeoutError
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for ny in range(max(0, y - 1), min(rows, y + 2)):
                for nx in range(max(0, x - 1), min(columns, x + 2)):
                    if cells[ny, nx]:
                        cells[ny, nx] = False
                        queue.append((ny, nx))
        if count >= 8:
            boxes.append(
                (x0 * CELL, y0 * CELL, min(width, (x1 + 1) * CELL), min(height, (y1 + 1) * CELL))
            )
    return boxes


def _seal(mask: Any, box: tuple[int, int, int, int], scale: float) -> bool:
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    if not (
        22 <= width / scale <= 180 and 22 <= height / scale <= 180 and 0.65 <= width / height <= 1.5
    ):
        return False
    ys, xs = np.nonzero(mask[y0:y1, x0:x1])
    if not 0.015 <= len(xs) / (width * height) <= 0.45:
        return False
    dx, dy = (xs + 0.5 - width / 2) / (width / 2), (ys + 0.5 - height / 2) / (height / 2)
    radius = np.sqrt(dx * dx + dy * dy)
    annulus = (radius >= 0.65) & (radius <= 1.12)
    if float(np.mean(annulus)) < 0.55 or float(np.mean(radius > 1.18)) > 0.05:
        return False
    angles = np.arctan2(dy[annulus], dx[annulus])
    sectors = np.floor((angles + math.pi) * 16 / (2 * math.pi)).astype(int) % 16
    return len(np.unique(sectors)) >= 14


def _signature(mask: Any, box: tuple[int, int, int, int], scale: float) -> bool:
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    if not (35 <= width / scale <= 220 and 8 <= height / scale <= 65 and 2 <= width / height <= 10):
        return False
    region = mask[y0:y1, x0:x1]
    if not 0.015 <= float(np.mean(region)) <= 0.38:
        return False
    # Straight rules, boxes and single sloping strokes do not oscillate like handwriting.
    centers = []
    for chunk in np.array_split(region, 16, axis=1):
        ys, _ = np.nonzero(chunk)
        if len(ys):
            centers.append(float(np.mean(ys)))
    if len(centers) < 12:
        return False
    delta = np.diff(centers)
    signs = np.sign(delta[np.abs(delta) > max(1, height * 0.08)])
    return len(signs) >= 4 and int(np.sum(signs[1:] != signs[:-1])) >= 3


def _pdf_box(page: Any, box: tuple[int, int, int, int], width: int, height: int) -> list[float]:
    rect = page.rect
    x0, y0, x1, y1 = box
    visual = pymupdf.Rect(
        x0 * rect.width / width,
        y0 * rect.height / height,
        x1 * rect.width / width,
        y1 * rect.height / height,
    )
    return [round(float(value), 3) for value in visual * page.derotation_matrix]


def detect_presence(path: str | Path) -> dict[str, Any]:
    """Inspect only the first bounded pages; return proposals and explicit coverage, no scores."""
    deadline = time.monotonic() + WALL_SECONDS
    pages: list[dict[str, Any]] = []
    pixels = 0
    with pymupdf.open(path) as document:
        if document.needs_pass:
            raise ValueError("encrypted document")
        page_count = document.page_count
        for index in range(min(page_count, MAX_PAGES)):
            base: dict[str, Any] = {
                "page_no": index + 1,
                "status": "not_checked",
                "reason": None,
                "seal_status": "unknown",
                "signature_status": "unknown",
                "seal_reason": "grayscale_unsupported_or_no_chromatic_candidate",
                "signature_reason": "no_candidate_not_absence",
                "candidates": [],
                "regions_truncated": False,
            }
            try:
                if time.monotonic() > deadline:
                    raise TimeoutError
                page = document[index]
                rect = page.rect
                if (
                    not math.isfinite(rect.width * rect.height)
                    or rect.width <= 0
                    or rect.height <= 0
                ):
                    raise ValueError("page geometry")
                scale = (
                    min(
                        1.5,
                        math.sqrt(MAX_PAGE_PIXELS / (rect.width * rect.height)),
                        MAX_DIMENSION / max(rect.width, rect.height),
                    )
                    * 0.98
                )
                pix = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False
                )
                if (
                    pix.width * pix.height > MAX_PAGE_PIXELS
                    or pixels + pix.width * pix.height > MAX_TOTAL_PIXELS
                ):
                    base["reason"] = "pixel_limit"
                    pages.append(base)
                    continue
                pixels += pix.width * pix.height
                rgb = (
                    np.frombuffer(pix.samples, dtype=np.uint8)
                    .reshape(pix.height, pix.width, 3)
                    .astype(np.int16)
                )
                high, low = rgb.max(axis=2), rgb.min(axis=2)
                chromatic = (
                    (high - low >= 55)
                    & (low < 185)
                    & ((rgb[:, :, 2] - rgb[:, :, 0] > 35) | (rgb[:, :, 0] - rgb[:, :, 1] > 45))
                )
                strokes = (high < 175) | chromatic
                dates: list[dict[str, Any]] = []
                blocks = page.get_text(
                    "blocks", flags=pymupdf.TEXTFLAGS_BLOCKS & ~pymupdf.TEXT_PRESERVE_IMAGES
                )
                if len(blocks) > MAX_TEXT_BLOCKS:
                    base["reason"] = "text_regions_limit"
                    pages.append(base)
                    continue
                for block in blocks:
                    if block[6] != 0:
                        continue
                    visual = pymupdf.Rect(block[:4]) * page.rotation_matrix
                    x0, y0, x1, y1 = (
                        max(0, int(visual.x0 * scale) - 2),
                        max(0, int(visual.y0 * scale) - 2),
                        min(pix.width, math.ceil(visual.x1 * scale) + 2),
                        min(pix.height, math.ceil(visual.y1 * scale) + 2),
                    )
                    strokes[y0:y1, x0:x1] = False
                    match = _DATE.search(str(block[4])[:2000])
                    if match and len(dates) < 20:
                        dates.append(
                            {"text": match.group(), "bbox": [round(float(v), 3) for v in block[:4]]}
                        )
                candidates = []
                for kind, mask, predicate in (
                    ("seal_like", chromatic, _seal),
                    ("signature_like", strokes, _signature),
                ):
                    if float(np.mean(mask)) > 0.4:
                        continue  # dense image/solid content, not supported shape evidence
                    for box in _components(mask, deadline):
                        if predicate(mask, box, scale):
                            bbox = _pdf_box(page, box, pix.width, pix.height)
                            nearby = next(
                                (
                                    d
                                    for d in dates
                                    if pymupdf.Rect(d["bbox"]).intersects(
                                        pymupdf.Rect(
                                            bbox[0] - 60, bbox[1] - 40, bbox[2] + 60, bbox[3] + 40
                                        )
                                    )
                                ),
                                None,
                            )
                            candidates.append(
                                {
                                    "kind": kind,
                                    "bbox": bbox,
                                    "method_version": METHOD_VERSION,
                                    "nearby_date_like": nearby,
                                }
                            )
                base.update(
                    status="checked",
                    reason=None,
                    candidates=candidates[:MAX_REGIONS_PER_PAGE],
                    regions_truncated=len(candidates) > MAX_REGIONS_PER_PAGE,
                )
                for kind in ("seal", "signature"):
                    if any(c["kind"] == f"{kind}_like" for c in base["candidates"]):
                        base[f"{kind}_status"] = "candidates"
                        base[f"{kind}_reason"] = None
            except TimeoutError:
                base["reason"] = "time_limit"
            except Exception:
                base["reason"] = "page_unavailable"
            pages.append(base)
    return {
        "method_version": METHOD_VERSION,
        "experimental": True,
        "page_count": page_count,
        "pages": pages,
        "checked_pages": [p["page_no"] for p in pages if p["status"] == "checked"],
        "uninspected_pages": max(0, page_count - len(pages)),
        "page_limit": MAX_PAGES,
        "pixel_limit_per_page": MAX_PAGE_PIXELS,
        "region_limit_per_page": MAX_REGIONS_PER_PAGE,
    }
