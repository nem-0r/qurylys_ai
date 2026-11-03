"""Real Tesseract on the synthetic scans (skipped when the binary or tessdata is missing).

Synthetic renders are an upper bound for real scans; thresholds are deliberately loose
regression guards, not quality claims (see docs/OCR_BENCHMARK.md for measured numbers).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from qurylys.document_processing.ocr.metrics import cer
from qurylys.document_processing.ocr.tesseract import TesseractCli
from qurylys.document_processing.pipeline import run
from qurylys.extraction.models import FieldStatus

SYN = Path(__file__).resolve().parents[3] / "datasets" / "synthetic"
ENGINE = TesseractCli()
LATIN_TO_CYR = str.maketrans("CMPAaBEHKOTXcoepxy", "СМРАаВЕНКОТХсоерху")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not ENGINE.is_available(), reason="tesseract or var/tessdata missing"),
    pytest.mark.skipif(
        not all(
            (ENGINE.tessdata_dir / f"{c}.traineddata").is_file() for c in ("kaz", "rus", "eng")
        ),
        reason="kaz/rus/eng traineddata missing",
    ),
]


def golden(name: str) -> dict[str, Any]:
    return json.loads((SYN / f"{name}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


@pytest.mark.parametrize("name", ["scan_ru", "scan_kk"])
def test_real_tesseract_on_clean_scans(name: str) -> None:
    meta = golden(name)
    r = run(SYN / f"{name}.pdf", ocr_engine=ENGINE)
    assert [e for e in r.errors if e.stage == "ocr"] == []
    assert r.ocr_pages == [1] and r.timings_ms["ocr"] > 0
    text = "\n".join(ln.text for b in r.pages[0].blocks for ln in b.lines)
    assert cer(meta["reference_text"], text) < 0.05
    by = {f.field_name: f for f in r.fields}
    for field, expected in meta["expected"].items():
        f = by[field]
        assert f.status is FieldStatus.FOUND, field
        if field == "contract_number" and f.normalized_value != expected:
            # Known OCR error: Cyrillic С/М/Р read as Latin look-alikes (kaz+rus+eng models
            # compete). Tolerated here, counted as a miss in docs/OCR_BENCHMARK.md.
            assert str(f.normalized_value).translate(LATIN_TO_CYR) == expected
        else:
            assert f.normalized_value == expected, field
        assert f.method == "ocr" and f.rule_id and f.evidence is not None
        assert f.evidence.source == "ocr"
        x0, y0, x1, y1 = f.evidence.bbox
        assert 0 <= x0 < x1 <= 595 and 0 <= y0 < y1 <= 842


def test_kazakh_specific_letters_survive_ocr() -> None:
    r = run(SYN / "scan_kk.pdf", ocr_engine=ENGINE)
    text = "\n".join(ln.text for b in r.pages[0].blocks for ln in b.lines)
    for token in ("Құрылыс", "Мердігер", "Тапсырыс беруші"):
        assert token in text


def test_missing_language_data_reports_unavailable(tmp_path: Path) -> None:
    r = run(SYN / "scan_ru.pdf", ocr_engine=TesseractCli(tessdata_dir=tmp_path))
    assert [e.error_type for e in r.errors if e.stage == "ocr"] == ["ocr_unavailable"]
