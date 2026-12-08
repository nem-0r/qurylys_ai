"""Prepare vision inputs from one verified PDF byte snapshot. No model or publication.

The digest is an integrity binding, not an authenticated signature. The publication caller
must recheck the document/generation under its transaction guard; this module cannot do that.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from qurylys.document_processing.pdf import BBox, _load_page, extract_text_blocks, open_pdf
from qurylys.document_processing.vision import RENDER_VERSION, render_vision_region
from qurylys.extraction.models import ExtractedField
from qurylys.extraction.rules.text import PageText
from qurylys.extraction.vision.stage import (
    VisionValidation,
    build_vision_request,
    validate_vision_answer,
)
from qurylys.inference.vision import MAX_IMAGES, VisionImage, VisionRequest

SOURCE_VERSION = "vision-source-1.1.0"
MAX_SOURCE_BYTES = 25 * 1024 * 1024


@dataclass(frozen=True)
class VisionSource:
    project_id: UUID
    document_id: UUID
    generation_id: UUID
    original_sha256: str
    owner_job_id: UUID | None = None
    owner_attempt_id: UUID | None = None

    def __post_init__(self) -> None:
        if not all(
            isinstance(v, UUID) for v in (self.project_id, self.document_id, self.generation_id)
        ) or not re.fullmatch(r"[0-9a-f]{64}", self.original_sha256):
            raise ValueError("invalid vision source identity")
        if (self.owner_job_id is None) != (self.owner_attempt_id is None) or any(
            value is not None and not isinstance(value, UUID)
            for value in (self.owner_job_id, self.owner_attempt_id)
        ):
            raise ValueError("invalid vision owning job identity")


@dataclass(frozen=True)
class PreparedVision:
    source: VisionSource
    request: VisionRequest = field(repr=False)
    pages: tuple[PageText, ...] = field(repr=False)
    binding_sha256: str
    source_version: str = SOURCE_VERSION
    render_version: str = RENDER_VERSION


def _binding(
    source: VisionSource,
    request: VisionRequest,
    pages: Sequence[PageText],
    current: Sequence[ExtractedField],
) -> str:
    # Include geometry, not just text: a changed bbox must not acquire source provenance.
    payload = {
        "source": {k: str(v) for k, v in asdict(source).items()},
        "source_version": SOURCE_VERSION,
        "render_version": RENDER_VERSION,
        "request": request.model_dump(mode="json"),
        "pages": [asdict(p) for p in pages],
        "current": [f.model_dump(mode="json") for f in current],
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def prepare_vision_source(
    path: Path,
    source: VisionSource,
    current: Sequence[ExtractedField],
    regions: Sequence[tuple[int, BBox | None]],
) -> PreparedVision:
    """Render 1..2 explicit regions and text from the SAME bounded verified byte snapshot.

    No OCR is performed here; image-only pages yield no text evidence. The private temporary
    copy is removed on success and failure. Neither original paths nor PNG/text enter reprs.
    """
    if not 1 <= len(regions) <= MAX_IMAGES:
        raise ValueError("vision requires one or two source regions")
    with path.open("rb") as original:
        content = original.read(MAX_SOURCE_BYTES + 1)
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("vision source byte limit exceeded")
    if hashlib.sha256(content).hexdigest() != source.original_sha256:
        raise ValueError("vision original hash mismatch")
    images = []
    pages: dict[int, PageText] = {}
    with NamedTemporaryFile(suffix=".pdf") as snapshot:
        snapshot.write(content)
        snapshot.flush()
        for page_no, bbox in regions:
            rendered = render_vision_region(snapshot.name, page_no, bbox=bbox)
            images.append(
                VisionImage(
                    png_base64=base64.b64encode(rendered.png).decode("ascii"),
                    page_no=page_no,
                    bbox=rendered.bbox,
                    width=rendered.width,
                    height=rendered.height,
                )
            )
            if page_no not in pages:
                with open_pdf(snapshot.name) as doc:
                    rect = _load_page(doc, page_no).rect
                    width, height = float(rect.width), float(rect.height)
                pages[page_no] = PageText.from_blocks(
                    page_no, width, height, extract_text_blocks(snapshot.name, page_no)
                )
    request = build_vision_request(current, images)
    if request is None:
        raise ValueError("no unresolved vision fields")
    text_pages = tuple(pages.values())
    return PreparedVision(
        source, request, text_pages, _binding(source, request, text_pages, current)
    )


def validate_prepared_vision(
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    parsed: dict[str, object] | None,
) -> VisionValidation:
    """Refuse changed identity, generation, fields, request, text or geometry before validation.

    `source` must be freshly read by the caller. This does not lock or publish a generation.
    """
    if (
        prepared.source != source
        or prepared.source_version != SOURCE_VERSION
        or prepared.render_version != RENDER_VERSION
        or prepared.binding_sha256 != _binding(source, prepared.request, prepared.pages, current)
    ):
        return VisionValidation(error="stale_source_binding")
    return validate_vision_answer(prepared.request, current, parsed, prepared.pages)
