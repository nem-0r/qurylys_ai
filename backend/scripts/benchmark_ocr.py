# ruff: noqa: RUF001
"""OCR benchmark on the synthetic scanned fixtures (real measurements, no fabricated numbers).

Run from backend/:  uv run python scripts/benchmark_ocr.py [--reps 3] [--out results.json]

Driver mode spawns one child process per (config, fixture) so peak RSS is per run and not a
running maximum. ``--child CONFIG FIXTURE`` is the internal worker. Results are synthetic
renders (clean vector text rasterised, optionally degraded): an UPPER BOUND for real scans.
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_synthetic_pdfs as synth

from qurylys.document_processing import pdf
from qurylys.document_processing.ocr.metrics import (
    KAZAKH_LETTERS,
    cer,
    letter_recall,
    wer,
)
from qurylys.document_processing.ocr.tesseract import (
    DEFAULT_TESSDATA_DIR,
    TesseractCli,
)
from qurylys.document_processing.pipeline import run
from qurylys.extraction.models import FieldStatus

SYN = synth.DEFAULT_OUT
FIXTURES = [
    "scan_ru",
    "scan_kk",
    "scan_mixed",
    "scan_kk_degraded",
    "kk_letters",
    "kk_letters_degraded",
]
CONFIGS: dict[str, dict[str, Any]] = {
    "best": {"tessdata": DEFAULT_TESSDATA_DIR, "deskew": True, "binarize": False},
    "best_binarize": {"tessdata": DEFAULT_TESSDATA_DIR, "deskew": True, "binarize": True},
    "best_nodeskew": {"tessdata": DEFAULT_TESSDATA_DIR, "deskew": False, "binarize": False},
    "fast": {"tessdata": DEFAULT_TESSDATA_DIR.parent / "tessdata_fast", "deskew": True,
             "binarize": False},
}  # fmt: skip

# Benchmark-only page dense in Kazakh-specific letters (not a committed fixture).
KK_LETTER_LINES: list[synth.Line] = [(t, 10.0) for t in [
    "Қазақстан Республикасының құрылыс нормалары мен ережелері",
    "Ғимараттың іргетасы бетоннан және темірбетоннан жасалады",
    "Әкімшілік ғимарат үшін жұмыс құжаттамасы әзірленді",
    "Өндірістік нысандардың қауіпсіздігі ұлттық стандартқа сәйкес",
    "Бұл шартқа қол қойған тараптардың міндеттемелері үшін жауапкершілік",
    "Құрылыс-монтаж жұмыстарының құнына қосымша құн салығы кіреді",
    "Үй-жайдың ішкі әрлеуі мен сыртқы қасбеті жөнделеді",
    "Һәм ауа райының ықпалынан қорғау шаралары қабылданады",
    "Қала құрылысы жөніндегі ұйымның бас инженері бекітті",
    "Ұзындығы жүз елу метр, ені қырық метр болатын жолдың жобасы",
    "Інжу-маржан ғимараты ең үздік жоба деп танылды",
    "Жұмыстың нәтижесі тапсырыс берушіге тапсырылады",
]]  # fmt: skip


def fixture_pdf(name: str, workdir: Path) -> tuple[Path, str, dict[str, Any] | None]:
    """Return (pdf path, reference text, expected fields or None)."""
    if name.startswith("kk_letters"):
        font = synth.find_font(None)
        gray = synth.render_gray(KK_LETTER_LINES, font, synth.SCAN_DPI if name == "kk_letters"
                                 else synth.DEGRADED_DPI)  # fmt: skip
        if name.endswith("degraded"):
            gray = synth.degrade(gray)
        p = workdir / f"{name}.pdf"
        synth.write_pdf(
            synth.image_only_pdf(gray, jpeg_quality=60 if "degraded" in name else None), p
        )
        return p, synth.reference_text(KK_LETTER_LINES), None
    meta = json.loads((SYN / f"{name}.json").read_text(encoding="utf-8"))
    return SYN / f"{name}.pdf", meta["reference_text"], meta["expected"]


def child(config_name: str, fixture: str, reps: int) -> dict[str, Any]:
    cfg = CONFIGS[config_name]
    engine = TesseractCli(tessdata_dir=cfg["tessdata"])
    with tempfile.TemporaryDirectory() as td:
        path, reference, expected = fixture_pdf(fixture, Path(td))
        wall: list[float] = []
        stage: list[float] = []
        res = None
        for _ in range(reps):
            t0 = time.perf_counter()
            res = run(path, ocr_engine=engine, ocr_deskew=cfg["deskew"],
                      ocr_binarize=cfg["binarize"])  # fmt: skip
            wall.append((time.perf_counter() - t0) * 1000)
            stage.append(res.timings_ms.get("ocr", float("nan")))
        assert res is not None
        text = "\n".join(ln.text for pb in res.pages for b in pb.blocks for ln in b.lines)
        out: dict[str, Any] = {
            "config": config_name, "fixture": fixture,
            "cer": cer(reference, text), "wer": wer(reference, text),
            "errors": [e.model_dump() for e in res.errors],
            "wall_ms_median": statistics.median(wall), "wall_ms_first": wall[0],
            "ocr_stage_ms_median": statistics.median(stage),
            "mean_conf": res.ocr_mean_confidence.get(1),
            "peak_rss_mb_python": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20,
            "peak_rss_mb_tesseract": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 2**20,
            "kazakh_letters": {k: list(v) for k, v in letter_recall(reference, text).items()},
        }  # fmt: skip
        if expected is not None:
            by = {f.field_name: f for f in res.fields}
            ok = {
                k: by[k].status is FieldStatus.FOUND and by[k].normalized_value == v
                for k, v in expected.items()
            }
            out["fields_ok"] = ok
            out["field_accuracy"] = sum(ok.values()) / len(ok)
            out["methods"] = sorted({f.method for f in res.fields if f.status is FieldStatus.FOUND})
        # skew actually estimated on the render
        from qurylys.document_processing.ocr import preprocess as pp

        png = pdf.render_page(path, 1, 300)
        out["estimated_skew_deg"] = pp.estimate_skew(pp.decode_gray(png))
        return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--child", nargs=2, metavar=("CONFIG", "FIXTURE"))
    ap.add_argument("--configs", nargs="*", default=list(CONFIGS))
    args = ap.parse_args()
    if args.child:
        print("RESULT " + json.dumps(child(args.child[0], args.child[1], args.reps)))
        return
    rows: list[dict[str, Any]] = []
    for cfg in args.configs:
        for fx in FIXTURES:
            proc = subprocess.run(
                [sys.executable, __file__, "--child", cfg, fx, "--reps", str(args.reps)],
                capture_output=True, text=True, check=True,
            )  # fmt: skip
            line = next(ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT "))
            rows.append(json.loads(line[7:]))
            r = rows[-1]
            print(f"{cfg:14} {fx:20} CER {r['cer']:.4f} WER {r['wer']:.4f} "
                  f"{r['wall_ms_median']:.0f} ms", flush=True)  # fmt: skip
    meta = {
        "tesseract": TesseractCli().version(),
        "python": platform.python_version(),
        "pymupdf": pymupdf.__version__,
        "numpy": np.__version__,
        "machine": platform.platform(),
        "kazakh_letters": KAZAKH_LETTERS,
        "reps": args.reps,
    }
    result = {"meta": meta, "rows": rows}
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
