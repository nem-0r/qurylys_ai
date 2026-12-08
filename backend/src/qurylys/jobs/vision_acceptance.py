"""Durable historical candidate admission; no product prediction/job writes or models."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.models import VisionCandidateAcceptance
from qurylys.extraction.models import ExtractedField, FieldStatus
from qurylys.extraction.vision.source import PreparedVision, VisionSource
from qurylys.extraction.vision.stage import FIELD_TYPES, VALIDATION_VERSION
from qurylys.inference.base import ModelConfig
from qurylys.jobs.vision_publication import guard_current_vision_attempt
from qurylys.storage.base import Storage


@dataclass(frozen=True)
class VisionAcceptanceReceipt:
    """Historical metadata only; never permission to publish outside a fresh guard."""

    attempt_id: UUID
    project_id: UUID
    document_id: UUID
    generation_id: UUID
    original_sha256: str
    binding_sha256: str
    validation_version: str
    field_names: tuple[str, ...]


def _receipt(row: VisionCandidateAcceptance) -> VisionAcceptanceReceipt:
    return VisionAcceptanceReceipt(
        attempt_id=row.attempt_id,
        project_id=row.project_id,
        document_id=row.document_id,
        generation_id=row.generation_id,
        original_sha256=row.original_sha256,
        binding_sha256=row.binding_sha256,
        validation_version=row.validation_version,
        field_names=tuple(row.field_names),
    )


def accept_vision_candidates(
    session_factory: sessionmaker[Session],
    storage: Storage,
    attempt_id: UUID,
    *,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    config: ModelConfig,
) -> VisionAcceptanceReceipt:
    """Record one guarded admission, returning metadata only after successful COMMIT.

    This is an internal building block, NOT extraction publication or human approval.
    Candidates/values remain in the trusted immutable artifact. No new product run is
    made: current-run consumers must be integrated with an owning job first. Failed or
    uncertain writes propagate without replay; recover metadata via the read helper.
    """
    # Frozen DTOs still contain mutable page geometry/config dictionaries. Hold one
    # private snapshot throughout admission and receipt construction.
    prepared, source, current, config = copy.deepcopy((prepared, source, tuple(current), config))
    with guard_current_vision_attempt(
        session_factory,
        storage,
        attempt_id,
        prepared=prepared,
        source=source,
        current=current,
        config=config,
    ) as (session, validation):
        if session.get(VisionCandidateAcceptance, attempt_id) is not None:
            raise ValueError("vision candidate acceptance already exists")
        missing = {
            item.field_name: item.value_type
            for item in current
            if item.status == FieldStatus.NOT_FOUND and item.field_name in FIELD_TYPES
        }
        names = tuple(candidate.field_name for candidate in validation.fields)
        if (
            not names
            or len(set(names)) != len(names)
            or any(
                candidate.field_name not in missing
                or candidate.value_type != missing[candidate.field_name]
                or candidate.value_type != FIELD_TYPES.get(candidate.field_name)
                or candidate.method != "vlm"
                or candidate.requires_review is not True
                for candidate in validation.fields
            )
        ):
            raise ValueError("vision candidate acceptance refused")
        row = VisionCandidateAcceptance(
            attempt_id=attempt_id,
            project_id=source.project_id,
            document_id=source.document_id,
            generation_id=source.generation_id,
            original_sha256=source.original_sha256,
            binding_sha256=prepared.binding_sha256,
            validation_version=VALIDATION_VERSION,
            field_names=list(names),
        )
        session.add(row)
        session.flush()
        receipt = _receipt(row)
    return receipt


def read_vision_acceptance(
    session_factory: sessionmaker[Session],
    attempt_id: UUID,
    *,
    project_id: UUID,
    document_id: UUID,
) -> VisionAcceptanceReceipt | None:
    """Read exact historical metadata after e.g. a lost COMMIT acknowledgement.

    Internal caller must already be authorized for project/document. This deliberately
    does not revalidate current state, yield candidates or retry writes/model calls.
    Subsequent publication needs every freshness guard again. Missing is not proof a
    concurrent/uncertain transaction cannot commit later.
    """
    if not all(isinstance(value, UUID) for value in (attempt_id, project_id, document_id)):
        raise ValueError("invalid vision acceptance identity")
    with session_factory.begin() as session:
        row = session.get(VisionCandidateAcceptance, attempt_id, populate_existing=True)
        if row is None:
            return None
        if row.attempt_id != attempt_id or (row.project_id, row.document_id) != (
            project_id,
            document_id,
        ):
            raise ValueError("vision acceptance scope mismatch")
        receipt = _receipt(row)
    return receipt
