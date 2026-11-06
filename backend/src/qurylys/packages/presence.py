"""Hash-bound isolated presence proposals and strict small DTOs for package snapshots.

A candidate invites a human to inspect a region. Missing candidates are always unknown.
The original PDF is only read; this module does not persist reviews or modify source bytes.
"""

import hashlib
import math
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from qurylys.jobs.isolation import IsolationError, run_isolated

MAX_SOURCE_BYTES = 200 * 1024 * 1024
BBox = tuple[float, float, float, float]


class _DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DateLike(_DTO):
    text: Annotated[str, Field(pattern=r"^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$", max_length=10)]
    bbox: BBox


class PresenceCandidate(_DTO):
    kind: Literal["seal_like", "signature_like"]
    bbox: BBox
    method_version: Literal["presence-shapes-1-experimental"]
    nearby_date_like: DateLike | None = None

    @model_validator(mode="after")
    def finite_region(self) -> "PresenceCandidate":
        x0, y0, x1, y1 = self.bbox
        if not all(math.isfinite(value) for value in self.bbox) or not (
            0 <= x0 < x1 and 0 <= y0 < y1
        ):
            raise ValueError("Invalid PDF region")
        return self


class PresencePage(_DTO):
    page_no: int = Field(ge=1)
    status: Literal["checked", "not_checked"]
    reason: Literal["pixel_limit", "text_regions_limit", "time_limit", "page_unavailable"] | None
    seal_status: Literal["unknown", "candidates"]
    signature_status: Literal["unknown", "candidates"]
    seal_reason: Literal["grayscale_unsupported_or_no_chromatic_candidate"] | None
    signature_reason: Literal["no_candidate_not_absence"] | None
    candidates: list[PresenceCandidate] = Field(max_length=6)
    regions_truncated: bool


class PresenceReport(_DTO):
    method_version: Literal["presence-shapes-1-experimental"] = "presence-shapes-1-experimental"
    experimental: Literal[True] = True
    status: Literal["checked", "partially_checked", "not_checked"] = "not_checked"
    reason: (
        Literal[
            "source_unavailable",
            "source_mismatch",
            "source_size_limit",
            "resource_limit",
            "detector_unavailable",
        ]
        | None
    ) = None
    page_count: int | None = Field(default=None, ge=0)
    pages: list[PresencePage] = Field(default_factory=list, max_length=4)
    checked_pages: list[int] = Field(default_factory=list, max_length=4)
    uninspected_pages: int | None = Field(default=None, ge=0)
    page_limit: int = 4
    pixel_limit_per_page: int = 750_000
    region_limit_per_page: int = 6


def _matches(path: Path, expected_sha256: str, size_bytes: int) -> bool:
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            size += len(chunk)
            if size > size_bytes:
                return False
            digest.update(chunk)
    return size == size_bytes and digest.hexdigest() == expected_sha256


def inspect_presence(path: Path, *, expected_sha256: str, size_bytes: int) -> PresenceReport:
    """Read at most the bounded source, then execute native code with a real wall deadline."""
    if size_bytes <= 0 or size_bytes > MAX_SOURCE_BYTES:
        return PresenceReport(reason="source_size_limit")
    try:
        if not _matches(path, expected_sha256, size_bytes):
            return PresenceReport(reason="source_mismatch")
    except OSError:
        return PresenceReport(reason="source_unavailable")
    try:
        raw = run_isolated("presence", path, memory_mb=512, cpu_s=10, wall_timeout_s=12)
        # Native JSON arrays are lists; JSON validation safely handles strict tuple fields.
        import json

        report = PresenceReport.model_validate_json(json.dumps(raw))
        if not _matches(path, expected_sha256, size_bytes):
            return PresenceReport(reason="source_mismatch")
        report.status = (
            "checked"
            if report.pages and len(report.checked_pages) == report.page_count
            else "partially_checked"
            if report.checked_pages
            else "not_checked"
        )
        return report
    except IsolationError:
        return PresenceReport(reason="resource_limit")
    except Exception:
        return PresenceReport(reason="detector_unavailable")
