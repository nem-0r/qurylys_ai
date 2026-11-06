"""Synthetic shape coverage only: these cases are not a real-document quality benchmark."""

import hashlib
import json
import math
from pathlib import Path

import pymupdf
import pytest

from qurylys.document_processing.presence import MAX_PAGE_PIXELS, detect_presence
from qurylys.packages import presence


def fixture_pdf(
    path: Path, *, kind: str = "seal", rotation: int = 0, pages: int = 1, crop: bool = False
) -> tuple[bytes, tuple[float, float, float, float]]:
    with pymupdf.open() as canvas:
        pen = canvas.new_page(width=600, height=360)
        blue = (0.1, 0.18, 0.65)
        if kind in {"seal", "gray_seal"}:
            ink = blue if kind == "seal" else (0.2, 0.2, 0.2)
            pen.draw_oval(pymupdf.Rect(170, 65, 350, 245), color=ink, width=6)
            pen.draw_oval(pymupdf.Rect(182, 77, 338, 233), color=ink, width=3)
        elif kind == "signature":
            points = [pymupdf.Point(60 + x, 150 + int(25 * math.sin(x / 13))) for x in range(260)]
            pen.draw_polyline(points, color=blue, width=4)
        elif kind == "frame":
            pen.draw_rect(pymupdf.Rect(170, 65, 350, 245), color=blue, width=6)
        elif kind == "solid_logo":
            pen.draw_oval(pymupdf.Rect(170, 65, 350, 245), color=blue, fill=blue)
        elif kind == "rule":
            pen.draw_line((60, 150), (400, 150), color=(0.1, 0.1, 0.1), width=3)
        elif kind == "typed_scan":
            for y in range(40, 320, 20):
                pen.insert_text(
                    (20, y), "This is printed document text with numbers 12345", fontsize=10
                )
        image_bytes = pen.get_pixmap(colorspace=pymupdf.csRGB, alpha=False).tobytes("png")
    with pymupdf.open() as doc:
        for _ in range(pages):
            page = doc.new_page(width=600, height=800)
            page.insert_image(pymupdf.Rect(100, 400, 400, 580), stream=image_bytes)
            page.insert_text((110, 610), "Date: 12.11.2026")
            # This digital colored heading must not be treated as handwriting.
            page.insert_text(
                (80, 150), "Printed contract title", fontsize=30, color=(0.1, 0.2, 0.7)
            )
            if crop:
                page.set_cropbox(pymupdf.Rect(40, 60, 560, 760))
            page.set_rotation(rotation)
        data = doc.tobytes()
    path.write_bytes(data)
    # seal oval in unrotated original page points (crop-relative when cropped)
    target = (185.0, 432.5, 275.0, 522.5)
    if crop:
        target = tuple(v - (40 if i % 2 == 0 else 60) for i, v in enumerate(target))
    return data, target


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [False, True])
def test_colored_seal_candidate_maps_to_pdf_coordinates(
    tmp_path: Path, rotation: int, crop: bool
) -> None:
    path = tmp_path / "synthetic.pdf"
    original, expected = fixture_pdf(path, rotation=rotation, crop=crop)
    report = detect_presence(path)
    candidates = [c for c in report["pages"][0]["candidates"] if c["kind"] == "seal_like"]
    assert candidates
    assert candidates[0]["bbox"] == pytest.approx(expected, abs=5)
    assert report["pages"][0]["seal_status"] == "candidates"
    assert hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(original).digest()
    text = json.dumps(report).lower()
    assert all(
        word not in text
        for word in ("authentic", "genuine", "forged", "valid signature", "confidence")
    )


def test_signature_like_strokes_are_proposals_not_identity(tmp_path: Path) -> None:
    path = tmp_path / "signature.pdf"
    fixture_pdf(path, kind="signature")
    report = detect_presence(path)
    page = report["pages"][0]
    assert page["signature_status"] == "candidates"
    assert any(row["kind"] == "signature_like" for row in page["candidates"])
    assert page["seal_status"] == "unknown"


@pytest.mark.parametrize(
    "kind", ["blank", "gray_seal", "frame", "solid_logo", "rule", "typed_scan"]
)
def test_negative_and_confound_pages_stay_unknown_without_absence_claim(
    tmp_path: Path, kind: str
) -> None:
    path = tmp_path / "confound.pdf"
    fixture_pdf(path, kind=kind)
    page = detect_presence(path)["pages"][0]
    assert page["status"] == "checked"
    assert page["candidates"] == []
    assert page["seal_status"] == page["signature_status"] == "unknown"
    assert "grayscale_unsupported" in page["seal_reason"]


def test_page_cap_does_not_imply_document_absence(tmp_path: Path) -> None:
    path = tmp_path / "long.pdf"
    fixture_pdf(path, kind="blank", pages=6)
    report = detect_presence(path)
    assert report["checked_pages"] == [1, 2, 3, 4]
    assert report["uninspected_pages"] == 2
    assert report["pixel_limit_per_page"] == MAX_PAGE_PIXELS


def test_wrapper_rejects_changed_source_without_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "source.pdf"
    original, _ = fixture_pdf(path)
    called = []
    monkeypatch.setattr(presence, "run_isolated", lambda *a, **kw: called.append(True))
    report = presence.inspect_presence(path, expected_sha256="0" * 64, size_bytes=len(original))
    assert report.status == "not_checked" and report.reason == "source_mismatch"
    assert called == []


def test_wrapper_resource_failure_is_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "source.pdf"
    original, _ = fixture_pdf(path)

    def fail(*args: object, **kwargs: object) -> None:
        raise presence.IsolationError("timeout", "private native failure")

    monkeypatch.setattr(presence, "run_isolated", fail)
    report = presence.inspect_presence(
        path, expected_sha256=hashlib.sha256(original).hexdigest(), size_bytes=len(original)
    )
    assert report.reason == "resource_limit" and report.pages == []
    assert "private" not in report.model_dump_json()


def test_wrapper_executes_actual_isolated_primitive(tmp_path: Path) -> None:
    path = tmp_path / "source.pdf"
    original, _ = fixture_pdf(path)
    report = presence.inspect_presence(
        path, expected_sha256=hashlib.sha256(original).hexdigest(), size_bytes=len(original)
    )
    assert report.status == "checked", report.model_dump()
    assert report.pages[0].candidates[0].kind == "seal_like"
