"""Scan robustness in the OCR layer: orientation, enhancement, skew, quality gate, variants.

Synthetic images and fake engines only, except the two tests that use the real Tesseract CLI
(skipped when it or the language data is missing)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pymupdf
import pytest

from qurylys.document_processing.ocr.base import (
    OcrFailedError,
    OcrLine,
    OcrPage,
    OcrTimeoutError,
    OcrWord,
)
from qurylys.document_processing.ocr.enhance import (
    analyze,
    median3,
    normalize_background,
    sauvola,
)
from qurylys.document_processing.ocr.orientation import (
    QuarterTurn,
    detect_orientation,
    parse_osd,
    rotate_quarter,
)
from qurylys.document_processing.ocr.page_ocr import ISO_NOISY, ocr_page_best, plan_variants
from qurylys.document_processing.ocr.preprocess import (
    decode_gray,
    encode_png,
    estimate_skew,
    rotate,
)
from qurylys.document_processing.ocr.quality import (
    LOW_QUALITY_SCORE,
    dictionary_hits,
    score_page,
)
from qurylys.document_processing.ocr.tesseract import TesseractCli
from qurylys.document_processing.pipeline import run

GOOD_TEXT = (
    "Договор подряда на выполнение работ по строительству объекта между заказчиком и подрядчиком"
)
GARBAGE = ["©!|", "¦¦|!", "©©", "!!|¦", "©|!"]


def page_with_rect(
    w: int = 1000, h: int = 1400, rect: tuple[int, int, int, int] = (120, 200, 420, 260)
):
    img = np.full((h, w), 255, np.uint8)
    x0, y0, x1, y1 = rect
    img[y0:y1, x0:x1] = 0
    return img


def ink_bbox(img: np.ndarray) -> tuple[float, float, float, float]:
    ys, xs = np.nonzero(img < 128)
    return float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)


def text_like_page(w: int = 900, h: int = 1200, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.full((h, w), 255, dtype=np.uint8)
    for row in range(60, h - 60, 36):
        x = 60
        while x < w - 120:
            ww = int(rng.integers(20, 70))
            img[row : row + 14, x : x + ww] = 0
            x += ww + int(rng.integers(8, 18))
    return img


def words_page(
    texts: Sequence[str], conf: float, w: int, h: int, bbox=(100.0, 100.0, 300.0, 140.0)
) -> OcrPage:
    words = [OcrWord(text=t, confidence=conf, bbox=bbox) for t in texts]
    line = OcrLine(text=" ".join(texts), confidence=conf, bbox=bbox, words=words)
    return OcrPage(
        width_px=w, height_px=h, engine="fake", languages=["ru"], words=words, lines=[line]
    )


# ------------------------------------------------------------------ item 1: orientation


@pytest.mark.parametrize("deg", [0, 90, 180, 270])
def test_quarter_turn_maps_box_back_to_original(deg: int) -> None:
    rect = (120, 200, 420, 260)
    orig = page_with_rect(rect=rect)
    turned = rotate_quarter(orig, deg)
    if deg in (90, 270):
        assert turned.shape == (orig.shape[1], orig.shape[0])
    back = QuarterTurn(deg, orig.shape[1], orig.shape[0]).to_original_bbox(ink_bbox(turned))
    assert back == pytest.approx((120.0, 200.0, 420.0, 260.0), abs=0.01)


def test_rotate_quarter_clockwise_semantics() -> None:
    img = np.zeros((2, 3), np.uint8)
    img[0, 0] = 255  # top-left
    # clockwise 90: top-left goes to top-right of a 3x2 image
    out = rotate_quarter(img, 90)
    assert out.shape == (3, 2) and out[0, 1] == 255
    assert (rotate_quarter(rotate_quarter(img, 90), 270) == img).all()


class RectEngine:
    """Fake engine: 'recognizes' the dark rectangle as one word, in pixels of the image it
    received; reports the true rotation through OSD."""

    name = "fake"

    def __init__(self, deg_cw_needed: int, good: bool = True) -> None:
        self.deg = deg_cw_needed
        self.good = good
        self.calls = 0

    def detect_orientation(self, image_png: bytes) -> str:
        return f"Rotate: {self.deg}\nOrientation confidence: 12.5\n"

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        self.calls += 1
        g = decode_gray(image_png)
        box = ink_bbox(g)
        texts = ["Договор", "подряда", "работ"] if self.good else ["©!|"]
        return words_page(texts, 95.0 if self.good else 40.0, g.shape[1], g.shape[0], box)


@pytest.mark.parametrize("needed", [90, 180, 270])
def test_bbox_on_rotated_scan_maps_to_original_page(needed: int) -> None:
    """Critical: evidence boxes must land on the word in the ORIGINAL page (the scan as it was
    rendered, rotated), not in the internally turned-upright image."""
    rect = (120, 200, 420, 260)
    upright = page_with_rect(rect=rect)
    scan = rotate_quarter(upright, (360 - needed) % 360)  # what the scanner delivered
    res = ocr_page_best(encode_png(scan), RectEngine(needed), ["ru"], deskew=False)
    assert res.rotation_deg == needed and res.orientation.method == "osd"
    word = res.page.words[0]
    assert word.bbox == pytest.approx(ink_bbox(rotate_quarter(scan, needed)), abs=0.01)
    assert res.mapper is not None
    assert res.mapper.to_original_bbox(word.bbox) == pytest.approx(ink_bbox(scan), abs=0.01)


def test_rotation_and_deskew_compose_back_to_original() -> None:
    page = page_with_rect(900, 1200, (100, 150, 700, 400))
    skewed, _ = rotate(page, 3.0)
    scan = rotate_quarter(skewed, 270)  # needs 90 cw
    res = ocr_page_best(encode_png(scan), RectEngine(90), ["ru"])
    assert res.rotation_deg == 90 and abs(res.skew_deg) >= 0.3
    assert res.mapper is not None
    mapped = res.mapper.to_original_bbox(res.page.words[0].bbox)
    truth = ink_bbox(scan)
    # box of the levelled block mapped back encloses the real ink box (within rotation slack)
    assert mapped[0] <= truth[0] + 3 and mapped[1] <= truth[1] + 3
    assert mapped[2] >= truth[2] - 3 and mapped[3] >= truth[3] - 3
    assert mapped[0] >= truth[0] - 60 and mapped[3] <= truth[3] + 60


def test_parse_osd() -> None:
    assert parse_osd(
        "Orientation in degrees: 270\nRotate: 90\nOrientation confidence: 23.36\n"
    ) == (90, 23.36)
    assert parse_osd("garbage") is None
    assert parse_osd("Rotate: 45\nOrientation confidence: 5\n") is None


class DictEngine:
    """No OSD. Returns dictionary words only when the dark block sits in the top-left quadrant
    of the received image (= page upright)."""

    name = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        self.calls += 1
        g = decode_gray(image_png)
        ys, xs = np.nonzero(g < 128)
        upright = len(xs) > 0 and xs.mean() < g.shape[1] / 2 and ys.mean() < g.shape[0] / 2
        texts = GOOD_TEXT.split() if upright else ["xqzv", "kjh"]
        return words_page(texts, 90.0, g.shape[1], g.shape[0])


def block_page() -> np.ndarray:
    img = np.full((1600, 1200), 255, np.uint8)
    img[300:420, 200:500] = 0  # upper-left of the content
    return img


@pytest.mark.parametrize("needed", [0, 90, 180, 270])
def test_dictionary_fallback_finds_rotation(needed: int) -> None:
    eng = DictEngine()
    scan = rotate_quarter(block_page(), (360 - needed) % 360)
    res = detect_orientation(scan, eng, ["ru"])
    assert res.deg_cw == needed
    assert res.method == "dictionary"
    assert eng.calls <= 4  # bounded


def test_dictionary_fallback_ambiguous_keeps_zero() -> None:
    class Blind:
        name = "fake"

        def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
            return words_page(["xqzv"], 50.0, 100, 100)

    res = detect_orientation(block_page(), Blind(), ["ru"])
    assert res.deg_cw == 0 and res.method == "none"


def test_low_osd_confidence_falls_back_to_dictionary() -> None:
    class LowOsd(DictEngine):
        def detect_orientation(self, image_png: bytes) -> str:
            return "Rotate: 180\nOrientation confidence: 0.4\n"

    res = detect_orientation(block_page(), LowOsd(), ["ru"])
    assert res.deg_cw == 0 and res.method == "dictionary"


def test_blank_page_skips_orientation_work() -> None:
    eng = DictEngine()
    blank = np.full((800, 600), 255, np.uint8)
    res = detect_orientation(blank, eng, ["ru"], analyze(blank))
    assert res.deg_cw == 0 and eng.calls == 0


# ------------------------------------------------------------------ item 2: enhancement


def test_median3_matches_reference_median() -> None:
    rng = np.random.default_rng(3)
    img = rng.integers(0, 256, (40, 50), dtype=np.uint8)
    pad = np.pad(img, 1, mode="edge")
    stack = np.stack([pad[dy : dy + 40, dx : dx + 50] for dy in range(3) for dx in range(3)])
    assert (median3(img) == np.median(stack, axis=0).astype(np.uint8)).all()


def salt_pepper(img: np.ndarray, p: float, seed: int = 5) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = img.copy()
    r = rng.random(img.shape)
    out[r < p / 2] = 0
    out[r > 1 - p / 2] = 255
    return out


def test_median_removes_isolated_noise_and_stats_detect_it() -> None:
    page = np.full((600, 800), 255, np.uint8)
    for y in range(80, 520, 40):
        page[y : y + 12, 60:700] = 0
    noisy = salt_pepper(page, 0.03)
    assert analyze(page).iso_density < ISO_NOISY
    assert analyze(noisy).iso_density > ISO_NOISY
    assert analyze(median3(noisy)).iso_density < ISO_NOISY
    assert plan_variants(analyze(noisy))[0] == "denoise"
    assert plan_variants(analyze(page))[0] == "base"


def gradient_page() -> np.ndarray:
    page = np.full((800, 1000), 255.0)
    for y in range(80, 720, 40):
        page[y : y + 10, 80:900] = 60.0
    shade = np.linspace(1.0, 0.25, 1000)[None, :]  # strong left-to-right shadow
    return (page * shade).astype(np.uint8)


def test_background_normalisation_flattens_illumination() -> None:
    g = gradient_page()
    n = normalize_background(g)
    paper_before = g[10:40, :]  # no text rows
    paper_after = n[10:40, :]
    assert paper_before.std() > 40
    assert paper_after.std() < 8
    assert n[85:90, 100:880].mean() < n[10:40].mean() * 0.5  # text stays dark relative to paper
    plan = plan_variants(analyze(g))
    assert plan[:2] == ["base", "bgnorm"]  # plain first; the quality gate escalates


class ShadowSensitiveEngine:
    """Reads the page only when its paper level is even (as real OCR does on shadows)."""

    name = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        self.calls += 1
        g = decode_gray(image_png)
        left, right = float(g[10:40, 10:100].mean()), float(g[10:40, -100:-10].mean())
        even = right > 0.8 * left
        texts = GOOD_TEXT.split() * 5 if even else ["xqzv", "kjh"] * 5
        return words_page(texts, 92.0, g.shape[1], g.shape[0])


def test_shadowed_page_escalates_from_base_to_background_normalisation() -> None:
    eng = ShadowSensitiveEngine()
    res = ocr_page_best(encode_png(gradient_page()), eng, ["ru"], detect_rotation=False)
    assert [t.variant for t in res.trials] == ["base", "bgnorm"]
    assert res.variant == "bgnorm" and not res.low_quality


def test_sauvola_keeps_text_under_gradient_where_global_otsu_loses_it() -> None:
    g = gradient_page()
    s = sauvola(g)
    assert set(np.unique(s)) <= {0, 255}
    text_rows = s[82:88, 100:880]
    assert (text_rows == 0).mean() > 0.9  # ink kept across the whole shadow range
    assert (s[10:40] == 255).mean() > 0.99  # paper stays paper, including the dark side


def test_clean_page_is_almost_unchanged_by_normalisation() -> None:
    page = text_like_page()
    n = normalize_background(page)
    assert np.abs(n.astype(int) - page.astype(int)).mean() < 3


# ------------------------------------------------------------------ item 3: skew


@pytest.mark.parametrize("applied", [-9.0, -7.0, 7.0, 9.5])
def test_skew_search_covers_ten_degrees(applied: float) -> None:
    skewed, _ = rotate(text_like_page(), applied)
    assert estimate_skew(skewed) == pytest.approx(-applied, abs=0.3)


def test_skew_estimate_rejected_without_gain() -> None:
    rng = np.random.default_rng(9)
    noise = (rng.random((800, 800)) < 0.5).astype(np.uint8) * 255
    assert estimate_skew(noise) == 0.0
    assert estimate_skew(np.full((300, 300), 255, np.uint8)) == 0.0


# ------------------------------------------------------------------ item 5: quality gate


def test_dictionary_hits_ru_kk_and_stems() -> None:
    assert dictionary_hits(["Договор", "подряда", "және", "жұмыстарды", "Құрылыс", "xqzv"]) == 5
    assert dictionary_hits(["12345", "3", "-"]) == 0


def test_score_good_text_high_and_garbage_low() -> None:
    texts = GOOD_TEXT.split()
    good = score_page(texts * 20, [95.0] * len(texts) * 20, 1000, 1400)
    assert good.score > 0.8
    bad = score_page(GARBAGE * 10, [94.0] * 50, 1000, 1400)  # confident but garbage
    assert bad.garbage_share > 0.5 and bad.score < LOW_QUALITY_SCORE
    nonsense = score_page(["xqzv", "kjhg"] * 30, [94.0] * 60, 1000, 1400)
    assert nonsense.dictionary_ratio == 0.0 and nonsense.score < LOW_QUALITY_SCORE


def test_score_empty_and_sparse_pages() -> None:
    assert score_page([], [], 100, 100).score == 0.0
    sparse = score_page(["Договор"], [95.0], 2480, 3508)  # sparse but clean: not penalised
    assert sparse.score > 0.5
    inky = score_page(["Договор"], [95.0], 2480, 3508, ink_px=5_000_000)  # ink, no text
    assert inky.score < LOW_QUALITY_SCORE


class SequenceEngine:
    """Returns the prepared pages in call order (OSD absent)."""

    name = "fake"

    def __init__(self, pages: list[OcrPage | Exception]) -> None:
        self.pages = pages
        self.calls = 0

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        item = self.pages[min(self.calls, len(self.pages) - 1)]
        self.calls += 1
        if isinstance(item, Exception):
            raise item
        return item


def textual_scan() -> bytes:
    return encode_png(salt_pepper(text_like_page(), 0.02))


def test_best_variant_wins_by_quality_score_not_order() -> None:
    bad = words_page(["©!|", "¦¦"], 93.0, 900, 1200)
    good = words_page(GOOD_TEXT.split() * 20, 90.0, 900, 1200)
    eng = SequenceEngine([bad, good, good])
    res = ocr_page_best(textual_scan(), eng, ["ru"], detect_rotation=False)
    assert [t.variant for t in res.trials][:2] == ["denoise", "base"]  # noisy page: denoise first
    assert res.variant == "base" and not res.low_quality
    assert res.trials[0].score < res.trials[1].score


def test_good_first_variant_stops_early() -> None:
    good = words_page(GOOD_TEXT.split() * 20, 95.0, 900, 1200)
    eng = SequenceEngine([good])
    res = ocr_page_best(textual_scan(), eng, ["ru"], detect_rotation=False)
    assert eng.calls == 1 and len(res.trials) == 1


def test_all_variants_bad_marks_low_quality_and_keeps_engine_text() -> None:
    bad = words_page(["©!|", "¦¦"], 93.0, 900, 1200)
    eng = SequenceEngine([bad])
    res = ocr_page_best(textual_scan(), eng, ["ru"], detect_rotation=False, max_variants=3)
    assert eng.calls == 3 and res.low_quality
    assert [w.text for w in res.page.words] == ["©!|", "¦¦"]  # nothing invented or repaired


def test_budget_bounds_number_of_variants() -> None:
    bad = words_page(["©!|"], 90.0, 900, 1200)
    eng = SequenceEngine([bad])
    res = ocr_page_best(textual_scan(), eng, ["ru"], detect_rotation=False, page_budget_s=0.0)
    assert eng.calls == 1 and len(res.trials) == 1 and res.low_quality


def test_failed_variant_is_skipped_but_timeout_everywhere_raises() -> None:
    good = words_page(GOOD_TEXT.split() * 20, 90.0, 900, 1200)
    res = ocr_page_best(
        textual_scan(),
        SequenceEngine([OcrFailedError("boom"), good]),
        ["ru"],
        detect_rotation=False,
    )
    assert res.page is not None and res.trials[0].error == "boom"
    with pytest.raises(OcrTimeoutError):
        ocr_page_best(
            textual_scan(), SequenceEngine([OcrTimeoutError("slow")]), ["ru"], detect_rotation=False
        )


def test_blank_scan_is_not_flagged_low_quality() -> None:
    blank = encode_png(np.full((800, 600), 255, np.uint8))
    res = ocr_page_best(
        blank, SequenceEngine([words_page([], 0.0, 600, 800)]), ["ru"], detect_rotation=False
    )
    assert not res.low_quality


# ------------------------------------------------------------------ pipeline integration


def scan_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    png = pymupdf.Pixmap(pymupdf.csGRAY, 40, 40, bytes([200]) * 1600, False).tobytes("png")
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=png)
    doc.save(path)
    doc.close()
    return path


def test_pipeline_records_quality_metadata_and_flags_low_quality_fields(tmp_path: Path) -> None:
    path = scan_pdf(tmp_path / "s.pdf")
    lines_text = ["ДОГОВОР", "ПОДРЯДА", "№", "15/СМР-2025", "©!|", "¦¦"]
    words = [
        OcrWord(
            text=t,
            confidence=40.0,
            bbox=(300.0 + 150 * i, 600.0, 440.0 + 150 * i, 640.0),
            line_no=1,
        )
        for i, t in enumerate(lines_text)
    ]
    line = OcrLine(
        text=" ".join(lines_text), confidence=40.0, bbox=(300.0, 600.0, 1100.0, 640.0), words=words
    )
    page = OcrPage(
        width_px=2480, height_px=3508, engine="fake", languages=["ru"], words=words, lines=[line]
    )
    r = run(path, ocr_engine=SequenceEngine([page]))
    assert r.ocr_pages == [1]
    meta = r.ocr_page_meta[1]
    assert meta["rotation_deg"] == 0 and meta["variant"] in ("base", "bgnorm") and "quality" in meta
    assert r.ocr_low_quality_pages == [1]
    assert any(e.error_type == "ocr_low_quality" and e.page_no == 1 for e in r.errors)
    num = next(f for f in r.fields if f.field_name == "contract_number")
    assert num.normalized_value == "15/СМР-2025" and "ocr_low_quality" in num.flags
    assert num.evidence is not None and num.evidence.source == "ocr"


# ------------------------------------------------------------------ item 6: BoQ false alarm

KK_CONTRACT_OCR = """ЖҰМЫС ШАРТЫ № 27/ҚҰР-2025
Астана қ. 2025 жылғы «15» наурыз
ЖШС «Демо Құрылыс», бұдан әрі «Тапсырыс беруші» деп аталады, бір жағынан,
2. Жұмыстардың жалпы құны 3 480 500,50 теңге, ҚҚС қоса алғанда.
3. Жұмыстарды орындау мерзімі: 90 (тоқсан) күнтізбелік күн.
Тапсырыс беруші: ЖШС «Демо Құрылыс»
"""


def test_contract_text_is_not_a_boq_header_but_boq_headers_are() -> None:
    from qurylys.jobs.pymupdf_runner import _looks_like_boq_header

    assert not _looks_like_boq_header(KK_CONTRACT_OCR)
    assert not _looks_like_boq_header("Срок выполнения работ. Цена договора и сумма указаны выше.")
    assert _looks_like_boq_header("Ведомость\n№ Наименование работ Ед. изм. Кол-во Цена Сумма")
    # header wrapped over two OCR lines
    assert _looks_like_boq_header("№ Наименование Ед.\nизм. Количество Цена Сумма")


def test_scanned_kk_contract_gets_no_boq_incomplete_error() -> None:
    from decimal import Decimal

    from qurylys.jobs.pymupdf_runner import extract_boq
    from qurylys.jobs.runner import PageOutput, PipelineOutput

    syn = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"
    page = PageOutput(page_no=1, width=Decimal(595), height=Decimal(842), rotation=0,
                      has_text_layer=False, is_probably_scanned=True)  # fmt: skip
    out = extract_boq(
        syn / "contract_kk.pdf",
        PipelineOutput(pages=(page,), fields=(), pipeline_version="t"),
        ocr_text={1: KK_CONTRACT_OCR},
    )
    assert "tables" not in out.stage_errors
    boq = extract_boq(
        syn / "contract_kk.pdf",
        PipelineOutput(pages=(page,), fields=(), pipeline_version="t"),
        ocr_text={1: "Ведомость\n№ Наименование Ед. изм. Кол-во Цена Сумма"},
    )
    assert "BoQ is incomplete" in boq.stage_errors["tables"]


# ------------------------------------------------------------------ real Tesseract


def _tesseract_ready() -> bool:
    eng = TesseractCli()
    return eng.is_available() and all(
        (eng.tessdata_dir / f"{c}.traineddata").is_file() for c in ("rus", "eng", "kaz")
    )


needs_tesseract = pytest.mark.skipif(not _tesseract_ready(), reason="tesseract/tessdata missing")


@needs_tesseract
@pytest.mark.parametrize("applied_ccw", [90, 180, 270])
def test_real_tesseract_rotated_scan_word_box_maps_to_original(applied_ccw: int) -> None:
    pytest.importorskip("pymupdf")
    font_file = next(
        (
            p
            for p in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf")
            if Path(p).is_file()
        ),
        None,
    )
    if font_file is None:
        pytest.skip("no Cyrillic TTF font available")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="cyr", fontfile=font_file)
    y = 110.0
    for line in (
        "ДОГОВОР ПОДРЯДА № 15/СМР-2025",
        "Заказчик и Подрядчик заключили настоящий договор",
        "Срок выполнения работ составляет 90 календарных дней",
        "Стоимость работ по договору согласована сторонами",
    ):
        page.insert_text((60, y), line, fontname="cyr", fontsize=16)
        y += 44
    pix = page.get_pixmap(dpi=200)
    upright = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, 0]
    upright = np.ascontiguousarray(upright)
    doc.close()
    scan = np.ascontiguousarray(np.rot90(upright, k=applied_ccw // 90))
    eng = TesseractCli()
    res = ocr_page_best(encode_png(scan), eng, ["ru", "en"])
    assert res.rotation_deg == applied_ccw
    ref = eng.recognize(encode_png(upright), ["ru", "en"])
    assert res.mapper is not None
    ref_word = next(w for w in ref.words if w.text.startswith("ДОГОВОР"))
    got = next(w for w in res.page.words if w.text.startswith("ДОГОВОР"))
    mapped = res.mapper.to_original_bbox(got.bbox)
    # same word, same place in the ORIGINAL (rotated) page: reference box moved into scan space
    h, w = upright.shape
    d = (360 - applied_ccw) % 360
    x0, y0, x1, y1 = ref_word.bbox
    fwd = {
        90: lambda x, y: (h - y, x),
        180: lambda x, y: (w - x, h - y),
        270: lambda x, y: (y, w - x),
    }[d]
    pts = [fwd(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    expect = (
        min(p[0] for p in pts),
        min(p[1] for p in pts),
        max(p[0] for p in pts),
        max(p[1] for p in pts),
    )
    assert mapped == pytest.approx(expect, abs=8.0)
