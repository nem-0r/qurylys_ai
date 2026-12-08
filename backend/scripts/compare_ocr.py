"""Opt-in, local-only OCR comparison on existing SYNTHETIC benchmark fixtures.

No production engine selection changes. Paddle is imported only in its isolated worker,
with explicit existing model directories and Python network sockets disabled. No installer
or downloader is invoked. Use an OS network sandbox too for untrusted native extensions.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
import platform
import resource
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qurylys.document_processing import pdf
from qurylys.document_processing.ocr import preprocess as pp
from qurylys.document_processing.ocr.base import OcrFailedError, OcrLine, OcrPage, OcrWord
from qurylys.document_processing.ocr.convert import ocr_page_to_blocks
from qurylys.document_processing.ocr.metrics import cer, letter_recall, wer
from qurylys.document_processing.ocr.tesseract import TesseractCli
from qurylys.extraction.models import FieldStatus
from qurylys.extraction.rules.contract import extract_contract_fields
from qurylys.extraction.rules.text import PageText

fixtures = importlib.import_module("benchmark_ocr")
PROTOCOL = "synthetic-ocr-comparison-1"


def block_network() -> None:
    """Permanent guard in the disposable worker, installed BEFORE optional imports."""

    def guard(event: str, args: tuple[Any, ...]) -> None:
        if event == "socket.__new__" and args[1] in (socket.AF_INET, socket.AF_INET6):
            raise RuntimeError("network disabled in OCR comparison worker")
        if event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.connect"}:
            raise RuntimeError("network disabled in OCR comparison worker")

    sys.addaudithook(guard)


def model_manifest(directory: Path) -> list[dict[str, Any]]:
    """Require an exported Paddle3 inference model; identify bytes without changing them."""
    if directory.is_symlink():
        raise ValueError("model directory must not be a symlink")
    required = ("inference.json", "inference.pdiparams", "inference.yml")
    if any(not (directory / name).is_file() for name in required):
        raise ValueError(f"incomplete local Paddle model: {directory}")
    entries = []
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("model directories must not contain symlinks")
        if path.is_file():
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            entries.append(
                {
                    "file": str(path.relative_to(directory)),
                    "bytes": path.stat().st_size,
                    "sha256": digest,
                }
            )
    return entries


def paddle_page(
    result: Mapping[str, Any], width: int, height: int, langs: Sequence[str]
) -> OcrPage:
    """Paddle3 line polygons remain LINE boxes; never invent word-level evidence.

    Native scores 0..1 are scaled to the OcrEngine convention 0..100, uncalibrated.
    This adapter is for contract/text diagnostics, not word-box BoQ extraction.
    """
    try:
        texts, scores, polygons = result["rec_texts"], result["rec_scores"], result["rec_polys"]
        if not len(texts) == len(scores) == len(polygons):
            raise ValueError("inconsistent result lengths")
        lines: list[OcrLine] = []
        words: list[OcrWord] = []
        for index, (text, score, polygon) in enumerate(zip(texts, scores, polygons, strict=True)):
            if not isinstance(text, str):
                raise ValueError("text must be a string")
            points = np.asarray(polygon, dtype=float)
            score = float(score)
            if points.shape != (4, 2) or not np.isfinite(points).all():
                raise ValueError("invalid polygon")
            if not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError("invalid confidence")
            x0, y0 = points.min(axis=0)
            x1, y1 = points.max(axis=0)
            if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                raise ValueError("polygon outside input image")
            if not text.strip():
                continue
            word = OcrWord(
                text=text,
                confidence=score * 100,
                bbox=(x0, y0, x1, y1),
                block_no=index,
                line_no=index,
            )
            words.append(word)
            lines.append(
                OcrLine(
                    text=text,
                    confidence=word.confidence,
                    bbox=word.bbox,
                    words=[word],
                    block_no=index,
                )
            )
        return OcrPage(
            width_px=width,
            height_px=height,
            engine="paddleocr",
            languages=list(langs),
            words=words,
            lines=lines,
        )
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise OcrFailedError("invalid Paddle3 OCR result") from exc


class PaddleLocal:
    name = "paddleocr"

    def __init__(self, det: Path, rec: Path, det_name: str, rec_name: str) -> None:
        # Validate assets before any third-party import/model constructor.
        self.models = {"detection": model_manifest(det), "recognition": model_manifest(rec)}
        self.version = importlib.metadata.version("paddleocr")
        if self.version.split(".")[0] != "3":
            raise ValueError("this adapter requires PaddleOCR 3.x")
        module = importlib.import_module("paddleocr")
        self.ocr = module.PaddleOCR(
            text_detection_model_name=det_name,
            text_detection_model_dir=str(det.resolve()),
            text_recognition_model_name=rec_name,
            text_recognition_model_dir=str(rec.resolve()),
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            device="cpu",
            cpu_threads=1,
            enable_mkldnn=False,
        )

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        gray = pp.decode_gray(image_png)
        # Paddle expects HWC BGR; three identical grayscale channels preserve input pixels.
        result = list(self.ocr.predict(np.repeat(gray[:, :, None], 3, axis=2)))
        if len(result) != 1:
            raise OcrFailedError("expected exactly one Paddle image result")
        return paddle_page(result[0], gray.shape[1], gray.shape[0], langs)


def rss_mib(raw: float, system: str | None = None) -> float:
    # macOS ru_maxrss is bytes; Linux is KiB. Preserve old report bytes/results.
    return raw / (2**20 if (system or platform.system()) == "Darwin" else 1024)


def measure(
    engine: Any, path: Path, reference: str, expected: dict[str, Any] | None, reps: int
) -> list[dict[str, Any]]:
    samples = []
    for _ in range(reps):
        start = time.perf_counter()
        # One shared, fixed pass; no engine-confidence-dependent variant selection or OSD.
        gray = pp.decode_gray(pdf.render_page(path, 1, 300))
        skew = pp.estimate_skew(gray)
        mapper = None
        if abs(skew) >= pp.MIN_APPLY_DEG:
            gray, mapper = pp.rotate(gray, skew)
        png = pp.encode_png(gray)
        page = engine.recognize(png, ("kk", "ru", "en"))
        ocr_ms = (time.perf_counter() - start) * 1000
        blocks = ocr_page_to_blocks(page, 1, 300, mapper)
        with pymupdf.open(path) as doc:  # type: ignore[no-untyped-call]
            rect = doc[0].rect
        fields = extract_contract_fields([PageText.from_blocks(1, rect.width, rect.height, blocks)])
        by_name = {field.field_name: field for field in fields}
        ok = (
            None
            if expected is None
            else {
                key: key in by_name
                and by_name[key].status is FieldStatus.FOUND
                and by_name[key].normalized_value == value
                for key, value in expected.items()
            }
        )
        samples.append(
            {
                "cer": cer(reference, page.text),
                "wer": wer(reference, page.text),
                "fields_ok": ok,
                "kazakh_letters": letter_recall(reference, page.text),
                "render_preprocess_ocr_ms": ocr_ms,
                "wall_ms": (time.perf_counter() - start) * 1000,
                "image_sha256": hashlib.sha256(png).hexdigest(),
                "skew_deg": skew,
            }
        )
    return samples


def worker(args: argparse.Namespace) -> dict[str, Any]:
    block_network()
    initialized = time.perf_counter()
    if args.child[0] == "paddle":
        engine: Any = PaddleLocal(
            args.paddle_det_dir, args.paddle_rec_dir, args.paddle_det_name, args.paddle_rec_name
        )
        identity = {
            "version": engine.version,
            "models": engine.models,
            "detection_name": args.paddle_det_name,
            "recognition_name": args.paddle_rec_name,
            "geometry": "line",
        }
    else:
        engine = TesseractCli(timeout_s=min(120, args.timeout))
        models = []
        for name in ("kaz", "rus", "eng"):
            path = engine.tessdata_dir / f"{name}.traineddata"
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            models.append({"file": path.name, "bytes": path.stat().st_size, "sha256": digest})
        identity = {"version": engine.version(), "geometry": "word", "models": models}
    init_ms = (time.perf_counter() - initialized) * 1000
    with tempfile.TemporaryDirectory() as td:
        path, reference, expected = fixtures.fixture_pdf(args.child[1], Path(td))
        source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
        samples = measure(engine, path, reference, expected, args.reps)
    return {
        "status": "measured",
        "engine": args.child[0],
        "fixture": args.child[1],
        "identity": identity,
        "source_sha256": source_sha,
        "init_ms": init_ms,
        "samples": samples,
        "wall_ms_median": statistics.median(s["wall_ms"] for s in samples),
        "peak_self_rss_mib": rss_mib(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
        "peak_child_rss_mib": rss_mib(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--engines", nargs="+", choices=("tesseract", "paddle"), default=["tesseract"]
    )
    parser.add_argument(
        "--fixtures", nargs="+", choices=fixtures.FIXTURES, default=fixtures.FIXTURES
    )
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument(
        "--timeout",
        type=float,
        default=180,
        help="hard limit in seconds per isolated engine/fixture, including init",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="new output only; refuses to overwrite historical results",
    )
    parser.add_argument("--paddle-det-dir", type=Path)
    parser.add_argument("--paddle-rec-dir", type=Path)
    parser.add_argument("--paddle-det-name")
    parser.add_argument("--paddle-rec-name")
    parser.add_argument("--child", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.reps < 1 or args.reps > 20 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("reps must be 1..20 and timeout must be positive and finite")
    if ("paddle" in args.engines or (args.child and args.child[0] == "paddle")) and not all(
        (args.paddle_det_dir, args.paddle_rec_dir, args.paddle_det_name, args.paddle_rec_name)
    ):
        parser.error("Paddle requires explicit local detection/recognition directories and names")
    if not args.child and args.out.exists():
        parser.error("output already exists; choose a new path")
    return args


def run_isolated(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    """Kill the worker AND its OCR subprocess group on timeout (POSIX benchmark hosts)."""
    with subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise
        return subprocess.CompletedProcess(cmd, process.returncode, stdout, stderr)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.child:
        try:
            row = worker(args)
        except (importlib.metadata.PackageNotFoundError, ModuleNotFoundError, FileNotFoundError):
            row = {
                "engine": args.child[0],
                "fixture": args.child[1],
                "status": "unavailable",
                "reason": "dependency_or_asset_missing",
            }
        except ValueError:
            row = {
                "engine": args.child[0],
                "fixture": args.child[1],
                "status": "unavailable",
                "reason": "invalid_local_configuration",
            }
        print("RESULT " + json.dumps(row, allow_nan=False))
        return 0
    rows = []
    for engine in dict.fromkeys(args.engines):
        for fixture in dict.fromkeys(args.fixtures):
            cmd = [
                sys.executable,
                __file__,
                "--child",
                engine,
                fixture,
                "--reps",
                str(args.reps),
                "--timeout",
                str(args.timeout),
                "--out",
                str(args.out),
            ]
            for flag in ("paddle_det_dir", "paddle_rec_dir", "paddle_det_name", "paddle_rec_name"):
                if getattr(args, flag):
                    cmd.extend(["--" + flag.replace("_", "-"), str(getattr(args, flag))])
            try:
                proc = run_isolated(cmd, args.timeout)
                results = [ln[7:] for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")]
                if proc.returncode or len(results) != 1:
                    # No stderr/document text in aggregate report; unavailable != measured CER.
                    row = {
                        "engine": engine,
                        "fixture": fixture,
                        "status": "failed",
                        "reason": "worker_failed",
                        "exit_code": proc.returncode,
                    }
                else:
                    row = json.loads(results[0])
            except subprocess.TimeoutExpired:
                row = {
                    "engine": engine,
                    "fixture": fixture,
                    "status": "failed",
                    "reason": "timeout",
                }
            rows.append(row)
            print(f"{engine} {fixture}: {row['status']}", flush=True)
    inputs_match = all(
        len(
            {
                sample["image_sha256"]
                for row in rows
                if row["fixture"] == fixture and row["status"] == "measured"
                for sample in row["samples"]
            }
        )
        <= 1
        for fixture in args.fixtures
    )
    report = {
        "measured_inputs_match": inputs_match,
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "protocol": PROTOCOL,
        "synthetic_only": True,
        "preprocessing": "300dpi-gray-deskew-fixed-single-pass",
        "reps": args.reps,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pymupdf": pymupdf.__version__,
        "machine": platform.platform(),
        "rows": rows,
    }
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
    return int(not inputs_match or any(row["status"] != "measured" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
