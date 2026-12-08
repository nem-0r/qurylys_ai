"""Harness safety tests; simulated Paddle payloads are not accuracy evidence."""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
compare = importlib.import_module("compare_ocr")


def result() -> dict[str, Any]:
    return {
        "rec_texts": ["Құрылыс 12,50"],
        "rec_scores": [0.8],
        "rec_polys": np.array([[[1, 2], [20, 2], [20, 8], [1, 8]]]),
    }


def test_line_evidence_does_not_invent_word_boxes() -> None:
    page = compare.paddle_page(result(), 30, 10, ["kk"])
    assert page.text == "Құрылыс 12,50"
    assert len(page.words) == 1
    assert page.words[0].bbox == (1, 2, 20, 8)
    assert page.words[0].confidence == 80


@pytest.mark.parametrize(
    "key,value",
    [
        ("rec_scores", []),
        ("rec_scores", [float("nan")]),
        ("rec_scores", [float("inf")]),
        ("rec_scores", [1.1]),
        ("rec_scores", [-0.1]),
        ("rec_polys", [[[1, 2], [20, 8]]]),
        ("rec_polys", [[[1, 2], [31, 2], [31, 8], [1, 8]]]),
        ("rec_texts", [42]),
    ],
)
def test_malformed_output_is_not_success(key: str, value: Any) -> None:
    payload = result()
    payload[key] = value
    with pytest.raises(compare.OcrFailedError):
        compare.paddle_page(payload, 30, 10, ["kk"])


def test_missing_models_fail_before_import(tmp_path: Path, monkeypatch: Any) -> None:
    def forbidden(*args: Any) -> None:
        pytest.fail("optional dependency imported without local assets")

    monkeypatch.setattr(compare.importlib, "import_module", forbidden)
    with pytest.raises(ValueError, match="incomplete local"):
        compare.PaddleLocal(tmp_path, tmp_path, "det", "rec")


def test_manifest_tracks_bytes_and_refuses_symlinks(tmp_path: Path) -> None:
    for name in ("inference.json", "inference.pdiparams", "inference.yml"):
        (tmp_path / name).write_bytes(b"synthetic-test-only")
    old = compare.model_manifest(tmp_path)
    (tmp_path / "inference.pdiparams").write_bytes(b"changed-synthetic")
    assert old != compare.model_manifest(tmp_path)
    (tmp_path / "link").symlink_to(tmp_path / "inference.json")
    with pytest.raises(ValueError, match="symlinks"):
        compare.model_manifest(tmp_path)


def test_constructor_disables_auxiliary_models(tmp_path: Path, monkeypatch: Any) -> None:
    for name in ("inference.json", "inference.pdiparams", "inference.yml"):
        (tmp_path / name).write_bytes(b"synthetic-test-only")
    calls = []
    monkeypatch.setattr(compare.importlib.metadata, "version", lambda _: "3.0.3")
    monkeypatch.setattr(
        compare.importlib,
        "import_module",
        lambda _: SimpleNamespace(PaddleOCR=lambda **kwargs: calls.append(kwargs)),
    )
    compare.PaddleLocal(tmp_path, tmp_path, "explicit-det", "explicit-rec")
    assert calls[0]["text_detection_model_dir"] == str(tmp_path.resolve())
    assert calls[0]["text_recognition_model_name"] == "explicit-rec"
    assert calls[0]["device"] == "cpu"
    assert not any(
        calls[0][key]
        for key in ("use_doc_orientation_classify", "use_doc_unwarping", "use_textline_orientation")
    )


def test_network_guard_in_disposable_child() -> None:
    code = (
        f"import sys; sys.path.insert(0, {str(Path(compare.__file__).parent)!r}); "
        "import compare_ocr, socket; compare_ocr.block_network(); socket.socket()"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=20, check=False
    )
    assert proc.returncode != 0
    assert "network disabled in OCR comparison worker" in proc.stderr


@pytest.mark.parametrize(
    "flags",
    [
        ["--reps", "0"],
        ["--reps", "21"],
        ["--timeout", "nan"],
        ["--timeout", "-1"],
        ["--engines", "paddle"],
    ],
)
def test_invalid_configuration(tmp_path: Path, flags: list[str]) -> None:
    with pytest.raises(SystemExit):
        compare.parse_args(["--out", str(tmp_path / "new.json"), *flags])


def test_no_overwrite(tmp_path: Path) -> None:
    output = tmp_path / "history.json"
    output.write_text("immutable history")
    with pytest.raises(SystemExit):
        compare.main(["--out", str(output)])
    assert output.read_text() == "immutable history"


def test_platform_rss_units() -> None:
    assert compare.rss_mib(2**20, "Darwin") == 1
    assert compare.rss_mib(1024, "Linux") == 1


@pytest.mark.parametrize("failure", ["timeout", "failed"])
def test_failure_has_no_accuracy(tmp_path: Path, monkeypatch: Any, failure: str) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        if failure == "timeout":
            raise subprocess.TimeoutExpired("worker", 1)
        return SimpleNamespace(returncode=1, stdout="", stderr="PRIVATE")

    monkeypatch.setattr(compare.platform, "platform", lambda: "test-platform")
    monkeypatch.setattr(compare, "run_isolated", fail)
    output = tmp_path / "failed.json"
    assert compare.main(["--out", str(output), "--fixtures", "scan_ru", "--reps", "1"]) == 1
    row = json.loads(output.read_text())["rows"][0]
    assert row["status"] == "failed" and "cer" not in row
    assert "PRIVATE" not in output.read_text()


def test_metrics_keep_every_repetition(tmp_path: Path, monkeypatch: Any) -> None:
    page = compare.paddle_page(result(), 30, 10, ["kk"])
    responses = iter([page, page.model_copy(update={"lines": [], "words": []})])
    engine = SimpleNamespace(recognize=lambda *_: next(responses))
    monkeypatch.setattr(
        compare.pdf,
        "render_page",
        lambda *_: compare.pp.encode_png(np.full((10, 30), 255, dtype=np.uint8)),
    )
    monkeypatch.setattr(compare.pp, "estimate_skew", lambda _: 0)
    path = tmp_path / "synthetic.pdf"
    with compare.pymupdf.open() as doc:
        doc.new_page()
        doc.save(path)
    samples = compare.measure(engine, path, "Құрылыс 12,50", None, 2)
    assert [sample["cer"] for sample in samples] == [0, 1]
    assert samples[0]["image_sha256"] == samples[1]["image_sha256"]


def test_timeout_kills_the_whole_owned_process_group(tmp_path: Path) -> None:
    import time

    marker = tmp_path / "orphan-wrote"
    ready = tmp_path / "ready"
    descendant = (
        "import time; from pathlib import Path; "
        f"Path({str(ready)!r}).touch(); time.sleep(0.5); "
        f"Path({str(marker)!r}).touch()"
    )
    parent = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable, '-c', {descendant!r}]); time.sleep(10)"
    )
    with pytest.raises(subprocess.TimeoutExpired):
        compare.run_isolated([sys.executable, "-c", parent], 0.25)
    assert ready.exists(), "descendant must have started before timeout"
    time.sleep(0.6)
    assert not marker.exists(), "timed-out OCR descendant was left alive"


def test_cross_engine_image_mismatch_cannot_report_comparable_success(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    def fake(cmd: list[str], timeout: float) -> Any:
        engine = cmd[cmd.index("--child") + 1]
        row = {
            "engine": engine,
            "fixture": "scan_ru",
            "status": "measured",
            "samples": [{"image_sha256": engine}],
        }
        return SimpleNamespace(returncode=0, stdout="RESULT " + json.dumps(row))

    monkeypatch.setattr(compare, "run_isolated", fake)
    output = tmp_path / "mismatch.json"
    assert (
        compare.main(
            [
                "--out",
                str(output),
                "--fixtures",
                "scan_ru",
                "--engines",
                "tesseract",
                "paddle",
                "--paddle-det-dir",
                str(tmp_path),
                "--paddle-rec-dir",
                str(tmp_path),
                "--paddle-det-name",
                "test",
                "--paddle-rec-name",
                "test",
            ]
        )
        == 1
    )
    assert json.loads(output.read_text())["measured_inputs_match"] is False
