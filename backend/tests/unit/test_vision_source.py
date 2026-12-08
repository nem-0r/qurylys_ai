"""Source identity counterexamples on synthetic PDFs only; no provider/database."""

import hashlib
from dataclasses import replace
from uuid import uuid4

import pymupdf
import pytest

from qurylys.extraction.models import ExtractedField
from qurylys.extraction.vision.source import (
    VisionSource,
    prepare_vision_source,
    validate_prepared_vision,
)


@pytest.fixture
def inputs(tmp_path):
    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 60), "Contract ID Q-105")
        doc.save(path)
    source = VisionSource(uuid4(), uuid4(), uuid4(), hashlib.sha256(path.read_bytes()).hexdigest())
    fields = [ExtractedField.not_found("contract_number", "string")]
    return path, source, fields


def test_verified_snapshot_locates_actual_text_and_keeps_original(inputs):
    path, source, fields = inputs
    before = path.read_bytes()
    prepared = prepare_vision_source(path, source, fields, [(1, None)])
    result = validate_prepared_vision(prepared, source, fields, {"contract_number": "Q-105"})
    assert result.error is None
    assert result.fields[0].evidence is not None
    assert result.fields[0].evidence.page_no == 1
    assert result.fields[0].requires_review
    assert path.read_bytes() == before
    assert "Q-105" not in repr(prepared)
    assert str(path) not in repr(prepared)
    assert prepared.request.images[0].png_base64 not in repr(prepared)


@pytest.mark.parametrize("key", ["project_id", "document_id", "generation_id", "original_sha256"])
def test_changed_source_identity_refused(inputs, key):
    path, source, fields = inputs
    prepared = prepare_vision_source(path, source, fields, [(1, None)])
    changed = replace(source, **{key: "0" * 64 if key == "original_sha256" else uuid4()})
    assert validate_prepared_vision(prepared, changed, fields, {}).error == "stale_source_binding"


@pytest.mark.parametrize("change", ["text", "geometry", "request", "fields", "render", "protocol"])
def test_mutated_prepared_payload_refused(inputs, change):
    path, source, fields = inputs
    prepared = prepare_vision_source(path, source, fields, [(1, None)])
    if change == "text":
        prepared.pages[0].text = "Contract ID FORGED"
    elif change == "geometry":
        prepared.pages[0]._segs.clear()
    elif change == "request":
        prepared.request.json_schema["required"].clear()
    elif change == "fields":
        fields[0] = fields[0].model_copy(update={"reason": "changed"})
    elif change == "render":
        prepared = replace(prepared, render_version="different")
    else:
        prepared = replace(prepared, source_version="different")
    result = validate_prepared_vision(prepared, source, fields, {"contract_number": "Q-105"})
    assert result.error == "stale_source_binding"
    assert result.fields == []


def test_wrong_original_refused_before_native_render(inputs, monkeypatch):
    path, source, fields = inputs
    monkeypatch.setattr(
        "qurylys.extraction.vision.source.render_vision_region",
        lambda *a, **k: pytest.fail("must refuse before parsing"),
    )
    path.write_bytes(b"different bytes")
    with pytest.raises(ValueError, match="hash mismatch"):
        prepare_vision_source(path, source, fields, [(1, None)])


def test_source_replacement_during_render_cannot_replace_text(inputs, monkeypatch):
    path, source, fields = inputs
    import qurylys.extraction.vision.source as module

    render = module.render_vision_region

    def replace_original(*args, **kwargs):
        path.write_bytes(b"replaced after verified snapshot")
        return render(*args, **kwargs)

    monkeypatch.setattr(module, "render_vision_region", replace_original)
    prepared = prepare_vision_source(path, source, fields, [(1, None)])
    assert "Q-105" in prepared.pages[0].text
    assert prepared.source.original_sha256 == source.original_sha256
    # Fresh publication identity must still be checked separately by the database caller.


@pytest.mark.parametrize("regions", [[], [(1, None)] * 3])
def test_region_count_refused(inputs, regions):
    path, source, fields = inputs
    with pytest.raises(ValueError, match="regions"):
        prepare_vision_source(path, source, fields, regions)


def test_source_size_bounded_before_hash_and_parse(inputs, monkeypatch):
    path, source, fields = inputs
    monkeypatch.setattr("qurylys.extraction.vision.source.MAX_SOURCE_BYTES", 5)
    with pytest.raises(ValueError, match="byte limit"):
        prepare_vision_source(path, source, fields, [(1, None)])


def test_private_snapshot_removed_on_native_failure(inputs, monkeypatch):
    path, source, fields = inputs
    from pathlib import Path

    snapshots = []

    def fail(snapshot, *args, **kwargs):
        snapshots.append(Path(snapshot))
        assert snapshots[0].stat().st_mode & 0o777 == 0o600
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr("qurylys.extraction.vision.source.render_vision_region", fail)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        prepare_vision_source(path, source, fields, [(1, None)])
    assert not snapshots[0].exists()


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_rotated_snapshot_uses_displayed_geometry(inputs, rotation):
    path, source, fields = inputs
    with pymupdf.open(path) as doc:
        doc[0].set_rotation(rotation)
        content = doc.tobytes()
    path.write_bytes(content)
    source = replace(source, original_sha256=hashlib.sha256(content).hexdigest())
    prepared = prepare_vision_source(path, source, fields, [(1, None)])
    result = validate_prepared_vision(prepared, source, fields, {"contract_number": "Q-105"})
    assert result.fields[0].evidence is not None
    box = result.fields[0].evidence.bbox
    region = prepared.request.images[0].bbox
    assert region[0] <= box[0] < box[2] <= region[2]
    assert region[1] <= box[1] < box[3] <= region[3]


def test_cropped_region_does_not_locate_text_elsewhere_on_page(inputs):
    path, source, fields = inputs
    prepared = prepare_vision_source(path, source, fields, [(1, (100, 100, 300, 300))])
    result = validate_prepared_vision(prepared, source, fields, {"contract_number": "Q-105"})
    assert result.fields[0].evidence is None
    assert result.fields[0].requires_review


def test_image_only_page_keeps_answer_unlocated(inputs):
    path, source, fields = inputs
    with pymupdf.open() as doc:
        doc.new_page()
        content = doc.tobytes()
    path.write_bytes(content)
    source = replace(source, original_sha256=hashlib.sha256(content).hexdigest())
    prepared = prepare_vision_source(path, source, fields, [(1, None)])
    result = validate_prepared_vision(prepared, source, fields, {"contract_number": "Q-105"})
    assert prepared.pages[0].text == ""
    assert result.fields[0].evidence is None
