"""Three cheap regression cases of the scan-robustness benchmark (real Tesseract, real pipeline).

Skipped when tesseract or rus/kaz/eng tessdata is missing. The full benchmark lives in
backend/scripts/robustness (docs/ROBUSTNESS_BENCHMARK.md); these guards only catch gross
regressions (a clean image-only scan must stay fully correct; mild degradations must never
produce a WRONG contract value). They are not quality claims.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from qurylys.document_processing.ocr.tesseract import TesseractCli

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "robustness"
sys.path.insert(0, str(SCRIPTS))

import make_degraded  # noqa: E402
import run_benchmark  # noqa: E402

ENGINE = TesseractCli()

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


def run_case(tmp_path: Path, source: str, degradation: str, level: int) -> dict[str, Any]:
    if degradation == "clean":
        entry = make_degraded.generate_baseline(source, tmp_path)
    else:
        entry = make_degraded.generate_one(
            source, degradation, level, make_degraded.DEFAULT_SEED, tmp_path
        )
    entry["pdf"] = str(tmp_path / "pdfs" / f"{entry['id']}.pdf")  # absolute: ROOT / abs == abs
    return run_benchmark.process_entry(entry)


def statuses(rec: dict[str, Any]) -> dict[str, str]:
    return {k: v["status"] for k, v in rec["fields"].items()}


def test_clean_image_only_scan_is_fully_correct(tmp_path: Path) -> None:
    rec = run_case(tmp_path, "contract_ru", "clean", 0)
    assert rec["status"] == "ok" and rec["ocr_pages"] == [1]
    assert set(statuses(rec).values()) == {"correct"}, rec["fields"]


@pytest.mark.parametrize(
    ("source", "degradation", "level"),
    [("contract_kk", "faded", 1), ("contract_ru", "skew", 1)],
)
def test_mild_degradation_never_yields_wrong_values(
    tmp_path: Path, source: str, degradation: str, level: int
) -> None:
    rec = run_case(tmp_path, source, degradation, level)
    assert rec["status"] == "ok" and rec["ocr_pages"] == [1]
    st = statuses(rec)
    assert "wrong" not in st.values(), rec["fields"]
    assert sum(v == "correct" for v in st.values()) >= 5, st  # loose: mild case, 7 fields


def test_generator_is_deterministic(tmp_path: Path) -> None:
    a = make_degraded.generate_one("contract_ru", "blur", 1, 7, tmp_path / "a")
    b = make_degraded.generate_one("contract_ru", "blur", 1, 7, tmp_path / "b")
    assert a["pixel_sha256"] == b["pixel_sha256"] and a["seed"] == b["seed"]


@pytest.mark.xfail(
    strict=True,
    reason="known failure (docs/ROBUSTNESS_BENCHMARK.md): OCR drops the Kazakh letter in 'күн' "
    "(-> 'кун'), the deadline unit silently degrades calendar_day -> day. Remove the marker "
    "when Kazakh-letter folding / OCR preprocessing fixes it.",
)
def test_known_kazakh_deadline_unit_loss_under_jpeg(tmp_path: Path) -> None:
    rec = run_case(tmp_path, "contract_kk", "jpeg", 1)
    assert statuses(rec)["completion_deadline"] == "correct"
