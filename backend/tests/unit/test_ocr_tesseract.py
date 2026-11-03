"""Tesseract adapter: TSV parsing, language mapping and CLI error mapping (fake binaries)."""

from __future__ import annotations

import stat
from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing.ocr.base import (
    OcrEngine,
    OcrFailedError,
    OcrTimeoutError,
    OcrUnavailableError,
)
from qurylys.document_processing.ocr.tesseract import (
    TesseractCli,
    parse_tsv,
    png_size,
    to_tesseract_langs,
)

HEADER = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)
TSV = "\r\n".join(
    [
        HEADER,
        "1\t1\t0\t0\t0\t0\t0\t0\t1000\t1400\t-1\t",
        "2\t1\t1\t0\t0\t0\t10\t10\t500\t100\t-1\t",
        "4\t1\t1\t1\t1\t0\t10\t10\t500\t40\t-1\t",
        "5\t1\t1\t1\t1\t1\t10\t10\t100\t40\t96.5\t«Демо",
        "5\t1\t1\t1\t1\t2\t120\t12\t80\t38\t91\tҚұрылыс»",
        "5\t1\t1\t1\t2\t1\t10\t60\t60\t30\t-1\t42",  # conf -1 on a word -> None
        "5\t1\t1\t1\t2\t2\t80\t60\t60\t30\t88\t   ",  # whitespace-only text -> skipped
        '5\t1\t2\t1\t1\t1\t10\t200\t50\t20\t70\t"quoted"',
        "5\tgarbage",  # short row -> skipped
        "5\t1\t1\t1\t3\t1\tx\t0\t0\t0\t90\tbad",  # non-numeric -> skipped
    ]
)


def test_parse_tsv_words_lines_and_bboxes() -> None:
    page = parse_tsv(TSV, 1000, 1400, ["kk", "ru"])
    assert [w.text for w in page.words] == ["«Демо", "Құрылыс»", "42", '"quoted"']
    first = page.words[0]
    assert first.bbox == (10.0, 10.0, 110.0, 50.0)
    assert first.confidence == 96.5
    assert page.words[2].confidence is None
    assert [ln.text for ln in page.lines] == ["«Демо Құрылыс»", "42", '"quoted"']
    line0 = page.lines[0]
    assert line0.bbox == (10.0, 10.0, 200.0, 50.0)
    assert line0.confidence == pytest.approx((96.5 + 91) / 2)
    assert page.lines[1].confidence is None
    assert (page.width_px, page.height_px, page.engine) == (1000, 1400, "tesseract")
    assert page.text == '«Демо Құрылыс»\n42\n"quoted"'


def test_parse_tsv_empty_and_header_only() -> None:
    assert parse_tsv("", 10, 10, ["ru"]).words == []
    assert parse_tsv(HEADER + "\n", 10, 10, ["ru"]).lines == []


def test_lines_sorted_left_to_right() -> None:
    tsv = "\n".join(
        [
            "5\t1\t1\t1\t1\t2\t100\t0\t10\t10\t90\tB",
            "5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t90\tA",
        ]
    )
    assert parse_tsv(tsv, 200, 20, ["en"]).lines[0].text == "A B"


def test_language_mapping() -> None:
    assert to_tesseract_langs(["kk", "ru", "en"]) == "kaz+rus+eng"
    assert to_tesseract_langs(["kaz", "ru", "ru"]) == "kaz+rus"
    with pytest.raises(ValueError):
        to_tesseract_langs([])


def _png(w: int = 30, h: int = 20) -> bytes:
    return bytes(pymupdf.Pixmap(pymupdf.csGRAY, w, h, b"\xff" * (w * h), False).tobytes("png"))


def test_png_size_and_rejects_non_png() -> None:
    assert png_size(_png(30, 20)) == (30, 20)
    with pytest.raises(OcrFailedError):
        png_size(b"not a png at all, definitely")


def _fake_tesseract(tmp: Path, body: str) -> tuple[Path, Path]:
    tessdata = tmp / "tessdata"
    tessdata.mkdir()
    for code in ("kaz", "rus", "eng"):
        (tessdata / f"{code}.traineddata").write_bytes(b"x")
    script = tmp / "fake-tesseract"
    script.write_text("#!/bin/sh\n" + body + "\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script, tessdata


def test_cli_success_with_fake_binary(tmp_path: Path) -> None:
    body = f"cat >/dev/null\nprintf '%s\\n' '{HEADER}' '5\t1\t1\t1\t1\t1\t1\t2\t3\t4\t95\tOK'"
    script, tessdata = _fake_tesseract(tmp_path, body)
    eng = TesseractCli(tessdata_dir=tessdata, binary=str(script))
    assert isinstance(eng, OcrEngine)
    page = eng.recognize(_png(), ["kk", "ru", "en"])
    assert [w.text for w in page.words] == ["OK"]
    assert page.words[0].bbox == (1.0, 2.0, 4.0, 6.0)
    assert (page.width_px, page.height_px) == (30, 20)


def test_cli_nonzero_exit_maps_to_failed(tmp_path: Path) -> None:
    script, tessdata = _fake_tesseract(tmp_path, "cat >/dev/null; echo boom >&2; exit 3")
    eng = TesseractCli(tessdata_dir=tessdata, binary=str(script))
    with pytest.raises(OcrFailedError, match=r"exit 3.*boom"):
        eng.recognize(_png(), ["ru"])


def test_cli_timeout(tmp_path: Path) -> None:
    script, tessdata = _fake_tesseract(tmp_path, "exec sleep 5")
    eng = TesseractCli(tessdata_dir=tessdata, binary=str(script), timeout_s=0.3)
    with pytest.raises(OcrTimeoutError):
        eng.recognize(_png(), ["ru"])


def test_cli_missing_binary_and_language_data(tmp_path: Path) -> None:
    with pytest.raises(OcrUnavailableError):
        TesseractCli(tessdata_dir=tmp_path, binary="no-such-tesseract-binary").recognize(
            _png(), ["ru"]
        )
    script, tessdata = _fake_tesseract(tmp_path, "true")
    (tessdata / "kaz.traineddata").unlink()
    with pytest.raises(OcrUnavailableError, match="kaz"):
        TesseractCli(tessdata_dir=tessdata, binary=str(script)).recognize(_png(), ["kk"])


def test_tessdata_dir_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("QURYLYS_TESSDATA_DIR", str(tmp_path))
    assert TesseractCli().tessdata_dir == tmp_path
    assert TesseractCli(tessdata_dir=tmp_path / "x").tessdata_dir == tmp_path / "x"
