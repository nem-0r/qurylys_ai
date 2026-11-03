# ruff: noqa: RUF001, RUF002
"""Generate synthetic contract PDFs (+ JSON golden sidecars) into datasets/synthetic/.

All parties, numbers and amounts are invented. Run from backend/:

    uv run python scripts/make_synthetic_pdfs.py [--out DIR] [--font PATH]

A TrueType font covering Cyrillic and Kazakh letters is required (ә ғ қ ң ө ұ ү һ і). Lookup order:
--font, $QURYLYS_SYNTH_FONT, then common system locations (Arial, DejaVu Sans, Liberation Sans).
After writing, every text PDF is re-read and its glyphs verified.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "datasets" / "synthetic"
KAZAKH_LETTERS = "әғқңөұүһі"
FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
PASSWORD = "synthetic-pw"  # encrypted.pdf user password (synthetic, not a secret)

# --------------------------------------------------------------------------- content

Line = tuple[str, float]  # text, font size

CUSTOMER_RU = {"legal_form": "ТОО", "name": "Демо Строй"}
CONTRACTOR_RU = {"legal_form": "АО", "name": "Тест Монтаж"}
CUSTOMER_KK = {"legal_form": "ЖШС", "name": "Демо Құрылыс"}
CONTRACTOR_KK = {"legal_form": "АҚ", "name": "Тест Монтаж"}
CUSTOMER_MIX = {"legal_form": "ТОО", "name": "Демо Құрылыс"}
CONTRACTOR_MIX = {"legal_form": "ЖШС", "name": "Тест Монтаж Сервис"}

RU_LINES: list[Line] = [
    ("ДОГОВОР ПОДРЯДА № 15/СМР-2025", 14),
    ("г. Астана                                                    «15» марта 2025 г.", 10),
    ("", 10),
    ("ТОО «Демо Строй», именуемое в дальнейшем «Заказчик», с одной стороны, и", 10),
    ("АО «Тест Монтаж», именуемое в дальнейшем «Подрядчик», с другой стороны,", 10),
    ("заключили настоящий Договор о нижеследующем.", 10),
    ("", 10),
    ("1. Подрядчик обязуется выполнить строительно-монтажные работы на объекте", 10),
    ("«Демонстрационное здание» согласно техническому заданию Заказчика.", 10),
    ("2. Общая стоимость работ составляет 1 250 000,00 (один миллион двести пятьдесят", 10),
    ("тысяч) тенге, включая НДС 12%.", 10),
    ("3. Срок выполнения работ: до 31.12.2025 г.", 10),
    ("", 10),
    ("Заказчик: ТОО «Демо Строй»", 10),
    ("Подрядчик: АО «Тест Монтаж»", 10),
]
RU_EXPECTED: dict[str, Any] = {
    "contract_number": "15/СМР-2025",
    "contract_date": "2025-03-15",
    "customer": CUSTOMER_RU,
    "contractor": CONTRACTOR_RU,
    "total_amount": "1250000.00",
    "currency": "KZT",
    "completion_deadline": {"kind": "date", "date": "2025-12-31"},
}

NBSP = "\u00a0"
KK_LINES: list[Line] = [
    ("ЖҰМЫС ШАРТЫ № 27/ҚҰР-2025", 14),
    ("Астана қ.                                                   2025 жылғы «15» наурыз", 10),
    ("", 10),
    ("ЖШС «Демо Құрылыс», бұдан әрі «Тапсырыс беруші» деп аталады, бір жағынан,", 10),
    ("және АҚ «Тест Монтаж», бұдан әрі «Мердігер» деп аталады, екінші жағынан,", 10),
    ("осы Шартты төмендегідей жасасты.", 10),
    ("", 10),
    ("1. Мердігер «Демонстрациялық ғимарат» нысанында құрылыс-монтаж жұмыстарын", 10),
    ("орындауға міндеттенеді.", 10),
    (f"2. Жұмыстардың жалпы құны 3{NBSP}480{NBSP}500,50 теңге, ҚҚС қоса алғанда.", 10),
    ("3. Жұмыстарды орындау мерзімі: 90 (тоқсан) күнтізбелік күн.", 10),
    ("", 10),
    ("Тапсырыс беруші: ЖШС «Демо Құрылыс»", 10),
    ("Мердігер: АҚ «Тест Монтаж»", 10),
]
KK_EXPECTED: dict[str, Any] = {
    "contract_number": "27/ҚҰР-2025",
    "contract_date": "2025-03-15",
    "customer": CUSTOMER_KK,
    "contractor": CONTRACTOR_KK,
    "total_amount": "3480500.50",
    "currency": "KZT",
    "completion_deadline": {"kind": "duration", "amount": 90, "unit": "calendar_day"},
}

MIXED_LINES: list[Line] = [
    ("ДОГОВОР / ШАРТ № 33-2025", 14),
    ("г. Алматы / Алматы қ.                                          15.03.2025", 10),
    ("", 10),
    ("ТОО «Демо Құрылыс», именуемое в дальнейшем «Заказчик» / бұдан әрі", 10),
    ("«Тапсырыс беруші», и ЖШС «Тест Монтаж Сервис», именуемое в дальнейшем", 10),
    ("«Подрядчик» / бұдан әрі «Мердігер», заключили настоящий договор.", 10),
    ("", 10),
    ("Предмет договора / Шарттың мәні: құрылыс-монтаж жұмыстары, ремонт фасада.", 10),
    ("Общая стоимость договора / Шарт бағасы: 12 000 000 тенге (НДС включён).", 10),
    ("Срок выполнения работ / Орындау мерзімі: 120 (сто двадцать) рабочих дней.", 10),
]
MIXED_EXPECTED: dict[str, Any] = {
    "contract_number": "33-2025",
    "contract_date": "2025-03-15",
    "customer": CUSTOMER_MIX,
    "contractor": CONTRACTOR_MIX,
    "total_amount": "12000000.00",
    "currency": "KZT",
    "completion_deadline": {"kind": "duration", "amount": 120, "unit": "working_day"},
}

NOT_FOUND = {
    k: None
    for k in (
        "contract_number",
        "contract_date",
        "customer",
        "contractor",
        "total_amount",
        "currency",
        "completion_deadline",
    )
}

# --------------------------------------------------------------------------- helpers


def find_font(explicit: str | None) -> Path:
    candidates = [explicit, os.environ.get("QURYLYS_SYNTH_FONT"), *FONT_CANDIDATES]
    for c in candidates:
        if c and Path(c).is_file():
            font = pymupdf.Font(fontfile=c)
            missing = [ch for ch in KAZAKH_LETTERS + "ЁёЖж" if not font.has_glyph(ord(ch))]
            if not missing:
                return Path(c)
            print(f"skip font {c}: missing glyphs {missing}", file=sys.stderr)
    raise SystemExit(
        "No font with Cyrillic+Kazakh coverage found; pass --font or QURYLYS_SYNTH_FONT"
    )


def draw(page: pymupdf.Page, lines: list[Line], font: Path) -> None:
    page.insert_font(fontname="F0", fontfile=str(font))
    y = 72.0
    for text, size in lines:
        if text:
            page.insert_text((56, y), text, fontname="F0", fontsize=size)
        y += size * 1.9


def text_pdf(lines: list[Line], font: Path, rotation: int = 0) -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    draw(page, lines, font)
    if rotation:
        page.set_rotation(rotation)
    return doc


def write_pdf(doc: pymupdf.Document, path: Path, **save_kwargs: Any) -> None:
    doc.set_metadata({"title": "synthetic", "producer": "qurylys make_synthetic_pdfs"})
    doc.subset_fonts()  # keep files small (font is otherwise embedded whole)
    save_kwargs.setdefault("garbage", 3)
    save_kwargs.setdefault("deflate", True)
    doc.save(path, **save_kwargs)
    doc.close()


def sidecar(path: Path, data: dict[str, Any]) -> None:
    path.with_suffix(".json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def verify_roundtrip(path: Path, lines: list[Line]) -> None:
    """Re-extract text and check each source line (whitespace-collapsed) is present."""
    with pymupdf.open(path) as doc:
        got = " ".join(doc[0].get_text("text").split()).replace(NBSP, " ").replace("\xad", "-")
    for text, _ in lines:
        want = " ".join(text.split()).replace(NBSP, " ")
        if want and want not in got:
            raise SystemExit(f"glyph roundtrip failed in {path.name}: {want!r}")


# --------------------------------------------------------------------------- scanned fixtures

SCAN_DPI = 300
DEGRADED_DPI = 200
DEGRADED_SKEW_DEG = 1.5
DEGRADED_NOISE_SIGMA = 18.0
DEGRADED_JPEG_QUALITY = 60
DEGRADED_SEED = 20250315


def reference_text(lines: list[Line]) -> str:
    """Ground-truth text of a rendered page: one line per source line, spaces collapsed."""
    out = [" ".join(t.replace(NBSP, " ").split()) for t, _ in lines]
    return "\n".join(t for t in out if t)


def render_gray(lines: list[Line], font: Path, dpi: int) -> np.ndarray:
    doc = text_pdf(lines, font)
    pix = doc[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
    doc.close()
    return arr


def degrade(gray: np.ndarray) -> np.ndarray:
    """Deterministic scan-like damage: 3x3 box blur, 1.5 deg skew, grey paper, Gaussian noise."""
    from qurylys.document_processing.ocr.preprocess import rotate

    f = gray.astype(np.float32)
    padded = np.pad(f, 1, mode="edge")
    blurred = sum(
        padded[dy : dy + f.shape[0], dx : dx + f.shape[1]] for dy in range(3) for dx in range(3)
    ) / np.float32(9)
    rotated, _ = rotate(np.clip(blurred, 0, 255).astype(np.uint8), DEGRADED_SKEW_DEG)
    rng = np.random.default_rng(DEGRADED_SEED)
    paper = 0.92 * rotated.astype(np.float32) + 8.0  # slightly grey paper, lower contrast
    noisy = paper + rng.normal(0.0, DEGRADED_NOISE_SIGMA, size=paper.shape).astype(np.float32)
    return np.clip(noisy, 0, 255).astype(np.uint8)


def image_only_pdf(gray: np.ndarray, *, jpeg_quality: int | None = None) -> pymupdf.Document:
    h, w = gray.shape
    pix = pymupdf.Pixmap(pymupdf.csGRAY, w, h, gray.tobytes(), False)
    stream = pix.tobytes("jpeg", jpg_quality=jpeg_quality) if jpeg_quality else pix.tobytes("png")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=stream)
    return doc


def make_scans(out: Path, font: Path) -> None:
    base_page = {"width": 595.0, "height": 842.0, "rotation": 0}
    sources = (
        ("ru", "ru", RU_LINES, RU_EXPECTED),
        ("kk", "kk", KK_LINES, KK_EXPECTED),
        ("mixed", "mixed", MIXED_LINES, MIXED_EXPECTED),
    )
    for suffix, lang, lines, expected in sources:
        p = out / f"scan_{suffix}.pdf"
        write_pdf(image_only_pdf(render_gray(lines, font, SCAN_DPI)), p)
        sidecar(p, {
            "file": p.name, "language": lang, "pages": [base_page],
            "probable_scanned": True, "has_text_layer": False,
            "scan": {"source": f"contract_{suffix}.pdf", "dpi": SCAN_DPI, "degraded": False},
            "reference_text": reference_text(lines), "expected": expected,
        })  # fmt: skip
    p = out / "scan_kk_degraded.pdf"
    gray = degrade(render_gray(KK_LINES, font, DEGRADED_DPI))
    write_pdf(image_only_pdf(gray, jpeg_quality=DEGRADED_JPEG_QUALITY), p)
    sidecar(p, {
        "file": p.name, "language": "kk", "pages": [base_page],
        "probable_scanned": True, "has_text_layer": False,
        "scan": {
            "source": "contract_kk.pdf", "dpi": DEGRADED_DPI, "degraded": True,
            "skew_deg": DEGRADED_SKEW_DEG, "noise_sigma": DEGRADED_NOISE_SIGMA,
            "jpeg_quality": DEGRADED_JPEG_QUALITY, "seed": DEGRADED_SEED,
        },
        "reference_text": reference_text(KK_LINES), "expected": KK_EXPECTED,
    })  # fmt: skip


# --------------------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--font", default=None)
    args = ap.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    font = find_font(args.font)
    print(f"font: {font}")

    base_page = {"width": 595.0, "height": 842.0, "rotation": 0}

    for name, lang, lines, expected in (
        ("contract_ru", "ru", RU_LINES, RU_EXPECTED),
        ("contract_kk", "kk", KK_LINES, KK_EXPECTED),
        ("contract_mixed", "mixed", MIXED_LINES, MIXED_EXPECTED),
    ):
        p = out / f"{name}.pdf"
        write_pdf(text_pdf(lines, font), p)
        verify_roundtrip(p, lines)
        sidecar(p, {"file": p.name, "language": lang, "pages": [base_page], "expected": expected})

    p = out / "contract_ru_rotated90.pdf"
    write_pdf(text_pdf(RU_LINES, font, rotation=90), p)
    verify_roundtrip(p, RU_LINES)
    sidecar(
        p,
        {
            "file": p.name,
            "language": "ru",
            "pages": [{"width": 842.0, "height": 595.0, "rotation": 90}],
            "note": "Same content as contract_ru.pdf drawn upright, then /Rotate 90 applied.",
            "expected": RU_EXPECTED,
        },
    )

    # Scanned-like: contract_ru rendered to a bitmap, placed as the only page content.
    src = text_pdf(RU_LINES, font)
    pix = src[0].get_pixmap(dpi=110, colorspace=pymupdf.csGRAY)
    png = pix.tobytes("png")
    src.close()
    scan = pymupdf.open()
    page = scan.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=png)
    p = out / "scanned_like.pdf"
    write_pdf(scan, p)
    sidecar(
        p,
        {
            "file": p.name,
            "language": "ru",
            "pages": [base_page],
            "probable_scanned": True,
            "has_text_layer": False,
            "note": "'expected' is the no-OCR result (nothing extractable from a text layer). "
            "'expected_ocr' is what the OCR stage must recover (same content as contract_ru.pdf).",
            "expected": NOT_FOUND,
            "expected_ocr": RU_EXPECTED,
        },
    )

    # empty.pdf: zero bytes.
    p = out / "empty.pdf"
    p.write_bytes(b"")
    sidecar(p, {"file": p.name, "expected_error": "PdfEmptyError", "expected": None})

    # corrupt.pdf: valid header, deterministic junk body.
    p = out / "corrupt.pdf"
    junk = bytes((i * 131 + 17) % 251 for i in range(4096))
    p.write_bytes(b"%PDF-1.7\n" + junk)
    sidecar(p, {"file": p.name, "expected_error": "PdfCorruptError", "expected": None})

    # encrypted.pdf: AES-256, user password required.
    p = out / "encrypted.pdf"
    write_pdf(
        text_pdf(RU_LINES, font),
        p,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw=PASSWORD,
        owner_pw=PASSWORD + "-owner",
    )
    sidecar(
        p,
        {
            "file": p.name,
            "expected_error": "PdfEncryptedError",
            "user_password": PASSWORD,
            "expected": None,
        },
    )

    make_scans(out, font)
    print(f"wrote synthetic PDFs to {out}")


if __name__ == "__main__":
    main()
