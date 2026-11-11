"""Deterministic scan-degradation generator for the robustness benchmark.

Run from backend/:

    uv run python scripts/robustness/make_degraded.py            # everything -> var/robustness/
    uv run python scripts/robustness/make_degraded.py --only blur,stamp --sources contract_ru

Takes the born-digital synthetic goldens (datasets/synthetic), renders each page at 300 dpi and
applies one seeded degradation at three severity levels. Output: image-only PDFs (the page size
in points is preserved, so a lower-dpi scan is the same sheet at fewer pixels) plus
``manifest.json``. Only pymupdf + numpy are used (no PIL/OpenCV in the project dependencies), so
the geometry/blur/noise primitives are implemented here with numpy.

Determinism: every (source, degradation, level) gets its own ``numpy`` Generator seeded from
``sha256(base_seed|source|degradation|level)``; the manifest stores the SHA-256 of the raw pixels
of every page so a regeneration can be verified byte-for-byte on the image level.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

pymupdf: Any = importlib.import_module("pymupdf")  # untyped third-party package

ROOT = Path(__file__).resolve().parents[3]
SYN = ROOT / "datasets" / "synthetic"
OUT = ROOT / "var" / "robustness"

SOURCES: dict[str, dict[str, str]] = {
    "contract_ru": {"language": "ru", "doc_type": "contract"},
    "contract_kk": {"language": "kk", "doc_type": "contract"},
    "contract_mixed": {"language": "mixed", "doc_type": "contract"},
    "boq_ru_grid": {"language": "ru", "doc_type": "boq"},
    "boq_kk_grid": {"language": "kk", "doc_type": "boq"},
    "boq_ru_borderless": {"language": "ru", "doc_type": "boq"},
}
BASE_DPI = 300
DEFAULT_SEED = 20261111
Img = npt.NDArray[np.uint8]
Rng = np.random.Generator

# --------------------------------------------------------------------------- primitives


def _gray(img: Img) -> npt.NDArray[np.float32]:
    g: npt.NDArray[np.float32] = (
        img[..., 0] * 0.299 + img[..., 1] * 0.587 + img[..., 2] * 0.114
    ).astype(np.float32)
    return g


def _clip(a: npt.NDArray[Any]) -> Img:
    return np.clip(np.rint(a), 0, 255).astype(np.uint8)


def gaussian_blur(img: Img, sigma: float) -> Img:
    """Separable gaussian blur (float32, edge-replicated)."""
    r = max(1, math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2).astype(np.float32)
    k /= k.sum()
    a = img.astype(np.float32)
    for axis in (0, 1):
        pad = [(0, 0)] * 3
        pad[axis] = (r, r)
        p = np.pad(a, pad, mode="edge")
        n = a.shape[axis]
        out = np.zeros_like(a)
        for i, w in enumerate(k):
            sl = [slice(None)] * 3
            sl[axis] = slice(i, i + n)
            out += w * p[tuple(sl)]
        a = out
    return _clip(a)


def homography_warp(
    img: Img, h_inv: npt.NDArray[np.float64], fill: tuple[int, int, int], chunk: int = 256
) -> Img:
    """out(x, y) = img(h_inv @ (x, y, 1)) with bilinear sampling; outside -> ``fill``."""
    h, w = img.shape[:2]
    out = np.empty_like(img)
    xs = np.arange(w, dtype=np.float64)
    fill_arr = np.array(fill, dtype=np.float32)
    for y0 in range(0, h, chunk):
        y1 = min(h, y0 + chunk)
        gy, gx = np.meshgrid(np.arange(y0, y1, dtype=np.float64), xs, indexing="ij")
        den = h_inv[2, 0] * gx + h_inv[2, 1] * gy + h_inv[2, 2]
        sx = (h_inv[0, 0] * gx + h_inv[0, 1] * gy + h_inv[0, 2]) / den
        sy = (h_inv[1, 0] * gx + h_inv[1, 1] * gy + h_inv[1, 2]) / den
        inside = (sx >= 0) & (sx <= w - 1) & (sy >= 0) & (sy <= h - 1)
        sxc = np.clip(sx, 0, w - 1.001)
        syc = np.clip(sy, 0, h - 1.001)
        x0 = sxc.astype(np.int64)
        yy0 = syc.astype(np.int64)
        fx = (sxc - x0)[..., None].astype(np.float32)
        fy = (syc - yy0)[..., None].astype(np.float32)
        a = img[yy0, x0].astype(np.float32)
        b = img[yy0, x0 + 1].astype(np.float32)
        c = img[yy0 + 1, x0].astype(np.float32)
        d = img[yy0 + 1, x0 + 1].astype(np.float32)
        val = (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy
        val = np.where(inside[..., None], val, fill_arr)
        out[y0:y1] = _clip(val)
    return out


def rotate_small(img: Img, degrees: float) -> Img:
    """Rotate about the centre by ``degrees`` on the same canvas (white corners)."""
    h, w = img.shape[:2]
    t = math.radians(degrees)
    cx, cy = (w - 1) / 2, (h - 1) / 2
    # inverse map: rotate output coordinates by -t about the centre
    c, s = math.cos(t), math.sin(t)
    h_inv = np.array([[c, s, cx - c * cx - s * cy], [-s, c, cy + s * cx - c * cy], [0.0, 0.0, 1.0]])
    return homography_warp(img, h_inv, (255, 255, 255))


def solve_homography(
    src: npt.NDArray[np.float64], dst: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    """3x3 H with dst ~ H @ src for four point pairs."""
    rows: list[list[float]] = []
    for (x, y), (u, v) in zip(src, dst, strict=True):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    rhs = dst.reshape(-1)
    p = np.linalg.solve(np.array(rows, dtype=np.float64), rhs)
    return np.append(p, 1.0).reshape(3, 3)


def ink_pixels(img: Img, thr: float = 110.0) -> tuple[npt.NDArray[np.intp], npt.NDArray[np.intp]]:
    ys, xs = np.nonzero(_gray(img) < thr)
    return ys, xs


def draw_disk_path(mask: npt.NDArray[np.float32], pts: npt.NDArray[np.float64], r: int) -> None:
    h, w = mask.shape
    for x, y in pts:
        xi, yi = round(x), round(y)
        y0, y1, x0, x1 = max(0, yi - r), min(h, yi + r + 1), max(0, xi - r), min(w, xi + r + 1)
        if y0 < y1 and x0 < x1:
            mask[y0:y1, x0:x1] = 1.0


# --------------------------------------------------------------------------- degradations
# Each takes (img at 300 dpi, level 1..3, rng) and returns (img, params, dpi_of_result).

Result = tuple[Img, dict[str, Any], int]
Degrade = Callable[[Img, int, Rng], Result]


def _dpi_special(level: int) -> int:
    return {1: 200, 2: 150, 3: 100}[level]


def d_noop(img: Img, level: int, rng: Rng) -> Result:
    return img, {}, BASE_DPI


def d_rotation(img: Img, level: int, rng: Rng) -> Result:
    deg = {1: 90, 2: 180, 3: 270}[level]  # counter-clockwise, as np.rot90
    return np.ascontiguousarray(np.rot90(img, deg // 90)), {"rotation_ccw_deg": deg}, BASE_DPI


def d_skew(img: Img, level: int, rng: Rng) -> Result:
    deg = {1: 1.0, 2: 3.0, 3: 7.0}[level] * (1 if rng.random() < 0.5 else -1)
    return rotate_small(img, deg), {"angle_deg": deg}, BASE_DPI


def d_blur(img: Img, level: int, rng: Rng) -> Result:
    sigma = {1: 1.0, 2: 2.0, 3: 3.0}[level]
    return gaussian_blur(img, sigma), {"sigma_px_at_300dpi": sigma}, BASE_DPI


def d_noise_sp(img: Img, level: int, rng: Rng) -> Result:
    p = {1: 0.01, 2: 0.03, 3: 0.06}[level]
    out = img.copy()
    r = rng.random(img.shape[:2])
    out[r < p / 2] = 0
    out[(r >= p / 2) & (r < p)] = 255
    return out, {"fraction": p}, BASE_DPI


def d_noise_gauss(img: Img, level: int, rng: Rng) -> Result:
    sigma = {1: 15.0, 2: 30.0, 3: 50.0}[level]
    n = rng.normal(0.0, sigma, img.shape).astype(np.float32)
    return _clip(img.astype(np.float32) + n), {"sigma_levels": sigma}, BASE_DPI


def d_contrast(img: Img, level: int, rng: Rng) -> Result:
    c, b = {1: (0.6, 25), 2: (0.4, 45), 3: (0.25, 60)}[level]
    out = _clip((img.astype(np.float32) - 128.0) * c + 128.0 + b)
    return out, {"contrast": c, "brightness": b}, BASE_DPI


def d_illumination(img: Img, level: int, rng: Rng) -> Result:
    strength = {1: 0.3, 2: 0.5, 3: 0.7}[level]
    h, w = img.shape[:2]
    ang = rng.uniform(0, 2 * math.pi)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ramp = (xx / w - 0.5) * math.cos(ang) + (yy / h - 0.5) * math.sin(ang)  # -0.7..0.7
    ramp = (ramp - ramp.min()) / (ramp.max() - ramp.min())
    shade = 1.0 - strength * ramp
    cx, cy = rng.uniform(0.2, 0.8) * w, rng.uniform(0.2, 0.8) * h
    rad = 0.35 * w
    bump = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * rad**2)))
    shade = shade * (1.0 - 0.5 * strength * bump)
    out = _clip(img.astype(np.float32) * shade[..., None])
    return out, {"gradient_strength": strength, "angle_rad": round(float(ang), 4)}, BASE_DPI


def d_stamp(img: Img, level: int, rng: Rng) -> Result:
    radius, alpha = {1: 150, 2: 190, 3: 230}[level], {1: 0.55, 2: 0.75, 3: 0.95}[level]
    color = np.array([(40, 70, 200), (120, 50, 160)][int(rng.integers(0, 2))], dtype=np.float32)
    ys, xs = ink_pixels(img)
    k = int(rng.integers(0, len(ys))) if len(ys) else 0
    cy, cx = (int(ys[k]), int(xs[k])) if len(ys) else (img.shape[0] // 2, img.shape[1] // 2)
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    mask = ((np.abs(d - radius) < 6) | (np.abs(d - 0.8 * radius) < 3)).astype(np.float32)
    # stamp "text": rows of ticks inside the inner circle (not letters; keeps content synthetic)
    for row in range(-3, 4):
        for col in range(-5, 6):
            if (col + row + int(rng.integers(0, 2))) % 3 == 0:
                continue
            tx, ty = cx + col * 0.11 * radius, cy + row * 0.16 * radius
            sel = (np.abs(xx - tx) < 0.04 * radius) & (np.abs(yy - ty) < 0.05 * radius)
            mask[sel & (d < 0.7 * radius)] = 1.0
    m = (mask * alpha)[..., None]
    tint = 255.0 - (255.0 - color)  # multiply blend with the ink colour
    out = _clip(img.astype(np.float32) * (1 - m) + (img.astype(np.float32) * tint / 255.0) * m)
    params = {"radius_px": radius, "alpha": alpha, "color": color.astype(int).tolist(),
              "center_px": [cx, cy]}  # fmt: skip
    return out, params, BASE_DPI


def d_handwriting(img: Img, level: int, rng: Rng) -> Result:
    n = {1: 3, 2: 8, 3: 15}[level]
    h, w = img.shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    ys, xs = ink_pixels(img)
    for _ in range(n):
        k = int(rng.integers(0, len(ys))) if len(ys) else 0
        x, y = (float(xs[k]), float(ys[k])) if len(ys) else (w / 2, h / 2)
        heading = rng.uniform(-0.6, 0.6) + (math.pi if rng.random() < 0.2 else 0.0)
        pts = []
        length = int(rng.integers(250, 650))
        wob, freq = rng.uniform(0.02, 0.07), rng.uniform(0.01, 0.04)
        for i in range(length):
            heading += wob * math.sin(i * freq * 6) + rng.normal(0, 0.015)
            x += math.cos(heading)
            y += math.sin(heading) * 1.0
            pts.append((x, y))
        draw_disk_path(mask, np.array(pts), int(rng.integers(2, 4)))
    ink = np.array([25, 25, 120], dtype=np.float32)
    m = mask[..., None]
    out = _clip(img.astype(np.float32) * (1 - m) + ink * m)
    return out, {"strokes": n}, BASE_DPI


def d_crop(img: Img, level: int, rng: Rng) -> Result:
    f = {1: 0.03, 2: 0.06, 3: 0.10}[level]
    h, w = img.shape[:2]
    left, top, right, bottom = (float(rng.uniform(0.6 * f, f)) for _ in range(4))
    out = np.ascontiguousarray(
        img[int(top * h) : h - int(bottom * h), int(left * w) : w - int(right * w)]
    )
    fr = [round(v, 4) for v in (left, top, right, bottom)]
    return out, {"max_frac": f, "left_top_right_bottom": fr}, BASE_DPI


def d_perspective(img: Img, level: int, rng: Rng) -> Result:
    m = {1: 0.01, 2: 0.02, 3: 0.035}[level]
    h, w = img.shape[:2]
    src = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float64)
    jit = rng.uniform(-m, m, size=(4, 2)) * np.array([w, h])
    dst = src + jit
    h_fwd = solve_homography(src, dst)
    out = homography_warp(img, np.linalg.inv(h_fwd), (70, 70, 70))
    return out, {"corner_shift_frac": m, "shifts_px": np.rint(jit).astype(int).tolist()}, BASE_DPI


# name -> (function, level descriptions). "dpi" is special: re-render at lower dpi.
DEGRADATIONS: dict[str, tuple[Degrade, dict[int, str]]] = {
    "dpi": (d_noop, {1: "200 dpi", 2: "150 dpi", 3: "100 dpi"}),
    "rotation": (d_rotation, {1: "90", 2: "180", 3: "270"}),
    "skew": (d_skew, {1: "1 deg", 2: "3 deg", 3: "7 deg"}),
    "blur": (d_blur, {1: "sigma 1", 2: "sigma 2", 3: "sigma 3"}),
    "noise_sp": (d_noise_sp, {1: "1%", 2: "3%", 3: "6%"}),
    "noise_gauss": (d_noise_gauss, {1: "sigma 15", 2: "sigma 30", 3: "sigma 50"}),
    "jpeg": (d_noop, {1: "q60", 2: "q30", 3: "q15"}),
    "faded": (d_contrast, {1: "c0.6", 2: "c0.4", 3: "c0.25"}),
    "illumination": (d_illumination, {1: "30%", 2: "50%", 3: "70%"}),
    "stamp": (d_stamp, {1: "a0.55 r150", 2: "a0.75 r190", 3: "a0.95 r230"}),
    "handwriting": (d_handwriting, {1: "3 strokes", 2: "8 strokes", 3: "15 strokes"}),
    "crop": (d_crop, {1: "<=3%", 2: "<=6%", 3: "<=10%"}),
    "perspective": (d_perspective, {1: "1%", 2: "2%", 3: "3.5%"}),
}
JPEG_QUALITY = {1: 60, 2: 30, 3: 15}

# --------------------------------------------------------------------------- rendering / IO


def seed_for(base: int, source: str, degradation: str, level: int) -> int:
    h = hashlib.sha256(f"{base}|{source}|{degradation}|{level}".encode()).hexdigest()
    return int(h[:8], 16)


def render_page(page: Any, dpi: int) -> Img:
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()


def to_pixmap(img: Img) -> Any:
    h, w = img.shape[:2]
    return pymupdf.Pixmap(pymupdf.csRGB, w, h, np.ascontiguousarray(img).tobytes(), False)


def build_pdf(pages: list[tuple[Img, int]], out_path: Path, jpeg_quality: int | None) -> list[str]:
    """Image-only PDF; page size in points = pixels / dpi * 72. Returns pixel SHA-256 per page."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    hashes: list[str] = []
    for img, dpi in pages:
        h, w = img.shape[:2]
        hashes.append(hashlib.sha256(img.tobytes()).hexdigest())
        page = doc.new_page(width=w / dpi * 72, height=h / dpi * 72)
        pix = to_pixmap(img)
        data = pix.tobytes("jpeg", jpg_quality=jpeg_quality) if jpeg_quality else pix.tobytes("png")
        page.insert_image(page.rect, stream=data)
    doc.set_metadata({})
    doc.save(out_path, deflate=True, garbage=3)
    doc.close()
    return hashes


def generate_one(
    source: str, degradation: str, level: int, seed_base: int, out_dir: Path
) -> dict[str, Any]:
    fn, _desc = DEGRADATIONS[degradation]
    seed = seed_for(seed_base, source, degradation, level)
    src_pdf = SYN / f"{source}.pdf"
    doc = pymupdf.open(src_pdf)
    pages: list[tuple[Img, int]] = []
    params: dict[str, Any] = {}
    for pno, page in enumerate(doc):
        rng = np.random.default_rng(seed + pno)
        if degradation == "dpi":
            dpi = _dpi_special(level)
            pages.append((render_page(page, dpi), dpi))
            params = {"dpi": dpi}
            continue
        base = render_page(page, BASE_DPI)
        img, params, dpi = fn(base, level, rng)
        pages.append((img, dpi))
    doc.close()
    name = f"{source}__{degradation}__L{level}"
    pdf_path = out_dir / "pdfs" / f"{name}.pdf"
    q = JPEG_QUALITY[level] if degradation == "jpeg" else None
    if q:
        params = {"jpeg_quality": q}
    hashes = build_pdf(pages, pdf_path, q)
    info = SOURCES[source]
    return {
        "id": name,
        "source": source,
        "language": info["language"],
        "doc_type": info["doc_type"],
        "degradation": degradation,
        "level": level,
        "level_label": DEGRADATIONS[degradation][1][level],
        "seed": seed,
        "params": params,
        "pdf": str(pdf_path.relative_to(out_dir.parent.parent)),
        "pages": len(pages),
        "page_pixels": [list(p[0].shape[:2][::-1]) for p in pages],
        "pixel_sha256": hashes,
        "pdf_bytes": pdf_path.stat().st_size,
    }


def generate_baseline(source: str, out_dir: Path) -> dict[str, Any]:
    doc = pymupdf.open(SYN / f"{source}.pdf")
    pages = [(render_page(p, BASE_DPI), BASE_DPI) for p in doc]
    doc.close()
    name = f"{source}__clean__L0"
    pdf_path = out_dir / "pdfs" / f"{name}.pdf"
    hashes = build_pdf(pages, pdf_path, None)
    info = SOURCES[source]
    return {
        "id": name, "source": source, "language": info["language"],
        "doc_type": info["doc_type"], "degradation": "clean", "level": 0,
        "level_label": "300 dpi image-only control", "seed": 0, "params": {},
        "pdf": str(pdf_path.relative_to(out_dir.parent.parent)), "pages": len(pages),
        "page_pixels": [list(p[0].shape[:2][::-1]) for p in pages],
        "pixel_sha256": hashes, "pdf_bytes": pdf_path.stat().st_size,
    }  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--only", default=",".join(DEGRADATIONS), help="comma-separated degradations")
    ap.add_argument("--levels", default="1,2,3")
    a = ap.parse_args()
    out_dir: Path = a.out
    (out_dir / "pdfs").mkdir(parents=True, exist_ok=True)
    sources = [s for s in a.sources.split(",") if s]
    degs = [d for d in a.only.split(",") if d]
    levels = [int(x) for x in a.levels.split(",")]
    for s in sources:
        if s not in SOURCES:
            raise SystemExit(f"unknown source {s}")
    for d in degs:
        if d not in DEGRADATIONS:
            raise SystemExit(f"unknown degradation {d}")
    entries: list[dict[str, Any]] = []
    for s in sources:
        entries.append(generate_baseline(s, out_dir))
        print(f"{s} clean", flush=True)
        for d in degs:
            for lv in levels:
                entries.append(generate_one(s, d, lv, a.seed, out_dir))
                print(f"{s} {d} L{lv}", flush=True)
    manifest = {
        "generator": "backend/scripts/robustness/make_degraded.py",
        "base_seed": a.seed,
        "base_dpi": BASE_DPI,
        "pymupdf": pymupdf.__version__,
        "numpy": np.__version__,
        "entries": entries,
    }
    mpath = out_dir / "manifest.json"
    if mpath.exists() and (a.sources != ",".join(SOURCES) or a.only != ",".join(DEGRADATIONS)):
        old = json.loads(mpath.read_text())
        keep = {e["id"]: e for e in old["entries"]}
        keep.update({e["id"]: e for e in entries})
        manifest["entries"] = list(keep.values())
    mpath.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    print(f"wrote {len(manifest['entries'])} entries -> {mpath}")


if __name__ == "__main__":
    main()
