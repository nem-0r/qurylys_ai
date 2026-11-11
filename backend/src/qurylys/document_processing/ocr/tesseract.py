"""Tesseract engine driven through the CLI (no Python binding, no extra dependency)."""

from __future__ import annotations

import copy
import os
import shutil
import struct
import subprocess
from collections.abc import Sequence
from pathlib import Path

from qurylys.document_processing.ocr.base import (
    OcrFailedError,
    OcrLine,
    OcrPage,
    OcrTimeoutError,
    OcrUnavailableError,
    OcrWord,
    PixelBBox,
)

REPO_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_TESSDATA_DIR = REPO_ROOT / "var" / "tessdata"
TESSDATA_ENV = "QURYLYS_TESSDATA_DIR"
ISO_TO_TESSERACT = {"kk": "kaz", "kz": "kaz", "ru": "rus", "en": "eng"}
DEFAULT_TIMEOUT_S = 120.0
TSV_COLUMNS = 12


def to_tesseract_langs(langs: Sequence[str]) -> str:
    codes = [ISO_TO_TESSERACT.get(c.lower(), c) for c in langs]
    if not codes:
        raise ValueError("at least one language is required")
    return "+".join(dict.fromkeys(codes))


def png_size(png: bytes) -> tuple[int, int]:
    if png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
        raise OcrFailedError("input is not a PNG")
    w, h = struct.unpack(">II", png[16:24])
    return int(w), int(h)


def parse_tsv(tsv: str, width_px: int, height_px: int, languages: Sequence[str]) -> OcrPage:
    """Parse Tesseract TSV output. Robust to: header row, short/garbled rows (skipped),
    ``conf=-1`` (-> None), words containing quotes, empty/whitespace-only word text and
    CRLF line endings. Only level-5 rows are words; lines are rebuilt from
    (block, par, line) numbers so their text is reading-order."""
    words: list[OcrWord] = []
    for raw in tsv.splitlines():
        row = raw.rstrip("\r").split("\t", TSV_COLUMNS - 1)
        if len(row) < TSV_COLUMNS or row[0] != "5":
            continue
        text = row[11].strip()
        if not text:
            continue
        try:
            block, par, line = int(row[2]), int(row[3]), int(row[4])
            left, top, bw, bh = (float(v) for v in row[6:10])
            conf = float(row[10])
        except ValueError:
            continue
        words.append(
            OcrWord(
                text=text,
                confidence=None if conf < 0 else conf,
                bbox=(left, top, left + bw, top + bh),
                block_no=block,
                par_no=par,
                line_no=line,
            )
        )
    groups: dict[tuple[int, int, int], list[OcrWord]] = {}
    for w in words:
        groups.setdefault((w.block_no, w.par_no, w.line_no), []).append(w)
    lines: list[OcrLine] = []
    for (block, _par, _ln), ws in groups.items():
        ws.sort(key=lambda x: x.bbox[0])
        confs = [w.confidence for w in ws if w.confidence is not None]
        bbox: PixelBBox = (
            min(w.bbox[0] for w in ws),
            min(w.bbox[1] for w in ws),
            max(w.bbox[2] for w in ws),
            max(w.bbox[3] for w in ws),
        )
        lines.append(
            OcrLine(
                text=" ".join(w.text for w in ws),
                confidence=sum(confs) / len(confs) if confs else None,
                bbox=bbox,
                words=ws,
                block_no=block,
            )
        )
    return OcrPage(
        width_px=width_px,
        height_px=height_px,
        engine="tesseract",
        languages=list(languages),
        words=words,
        lines=lines,
    )


class TesseractCli:
    """``tesseract stdin stdout --tessdata-dir D -l kaz+rus+eng --psm 3 -c tessedit_create_tsv=1``.

    The ``tsv`` config name is not used: it is resolved from ``<tessdata>/configs/`` which the
    downloaded traineddata directory does not contain (tesseract then prints
    "Can't open tsv" and silently falls back to plain text).

    ``tessdata_dir`` resolution: argument, ``$QURYLYS_TESSDATA_DIR``, ``<repo>/var/tessdata``.
    ``OMP_THREAD_LIMIT=1`` is set by default: the LSTM engine gains nothing from OpenMP on a
    single page and oversubscribes cores when several workers run.
    """

    name = "tesseract"

    def __init__(
        self,
        tessdata_dir: str | Path | None = None,
        binary: str | None = None,
        psm: int = 3,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        omp_thread_limit: int | None = 1,
    ) -> None:
        env_dir = os.environ.get(TESSDATA_ENV)
        self.tessdata_dir = Path(tessdata_dir or env_dir or DEFAULT_TESSDATA_DIR)
        self.binary = binary or "tesseract"
        self.psm = psm
        self.timeout_s = timeout_s
        self.omp_thread_limit = omp_thread_limit
        self._version: str | None = None

    def resolve_binary(self) -> str:
        path = shutil.which(self.binary)
        if path is None:
            raise OcrUnavailableError(f"tesseract binary not found: {self.binary!r}")
        return path

    def is_available(self) -> bool:
        return shutil.which(self.binary) is not None and self.tessdata_dir.is_dir()

    def version(self) -> str:
        if self._version is None:
            proc = subprocess.run(
                [self.resolve_binary(), "--version"],
                capture_output=True, text=True, timeout=15, check=False,
            )  # fmt: skip
            out = (proc.stdout or proc.stderr).strip().splitlines()
            self._version = out[0] if out else "unknown"
        return self._version

    def with_timeout(self, timeout_s: float) -> TesseractCli:
        """Shallow copy with another per-call timeout (used to bound preprocessing variants)."""
        clone = copy.copy(self)
        clone.timeout_s = max(1.0, timeout_s)
        return clone

    def has_osd(self) -> bool:
        return (self.tessdata_dir / "osd.traineddata").is_file()

    def detect_orientation(self, image_png: bytes) -> str | None:
        """Raw ``--psm 0`` OSD report (``Rotate: N`` = clockwise degrees to make the page
        upright) or None when OSD is unavailable / fails ("Too few characters" etc.)."""
        if not self.has_osd():
            return None
        env = dict(os.environ)
        if self.omp_thread_limit is not None:
            env["OMP_THREAD_LIMIT"] = str(self.omp_thread_limit)
        cmd = [
            self.resolve_binary(), "stdin", "stdout",
            "--tessdata-dir", str(self.tessdata_dir), "--psm", "0",
        ]  # fmt: skip
        try:
            proc = subprocess.run(
                cmd, input=image_png, capture_output=True, timeout=min(self.timeout_s, 30.0),
                env=env, check=False,
            )  # fmt: skip
        except subprocess.TimeoutExpired as exc:
            raise OcrTimeoutError("tesseract OSD timed out") from exc
        except OSError as exc:
            raise OcrUnavailableError(f"cannot execute tesseract: {exc}") from exc
        if proc.returncode != 0:
            return None
        return proc.stdout.decode("utf-8", "replace")

    def recognize(self, image_png: bytes, langs: Sequence[str]) -> OcrPage:
        binary = self.resolve_binary()
        if not self.tessdata_dir.is_dir():
            raise OcrUnavailableError(f"tessdata dir not found: {self.tessdata_dir}")
        lang_arg = to_tesseract_langs(langs)
        for code in lang_arg.split("+"):
            if not (self.tessdata_dir / f"{code}.traineddata").is_file():
                raise OcrUnavailableError(f"missing {code}.traineddata in {self.tessdata_dir}")
        width, height = png_size(image_png)
        env = dict(os.environ)
        if self.omp_thread_limit is not None:
            env["OMP_THREAD_LIMIT"] = str(self.omp_thread_limit)
        cmd = [
            binary, "stdin", "stdout",
            "--tessdata-dir", str(self.tessdata_dir),
            "-l", lang_arg, "--psm", str(self.psm), "-c", "tessedit_create_tsv=1",
        ]  # fmt: skip
        try:
            proc = subprocess.run(
                cmd, input=image_png, capture_output=True, timeout=self.timeout_s,
                env=env, check=False,
            )  # fmt: skip
        except subprocess.TimeoutExpired as exc:
            raise OcrTimeoutError(f"tesseract exceeded {self.timeout_s}s") from exc
        except OSError as exc:
            raise OcrUnavailableError(f"cannot execute tesseract: {exc}") from exc
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()[:500]
            raise OcrFailedError(f"tesseract exit {proc.returncode}: {err}")
        return parse_tsv(proc.stdout.decode("utf-8", "replace"), width, height, langs)
