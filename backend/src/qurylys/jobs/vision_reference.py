"""Durable trusted vision artifact references, separate from field publication."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.models import VisionArtifactReference, VisionInvocationClaim
from qurylys.extraction.models import ExtractedField
from qurylys.extraction.vision.source import PreparedVision, VisionSource
from qurylys.extraction.vision.stage import VisionValidation
from qurylys.inference.base import ModelConfig
from qurylys.jobs.vision_artifacts import VisionArtifact, read_vision_attempt
from qurylys.jobs.vision_ledger import _matching_ledger, read_ledgered_vision_attempt
from qurylys.storage.base import Storage


def register_vision_artifact(
    session_factory: sessionmaker[Session],
    storage: Storage,
    artifact: VisionArtifact,
    *,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    config: ModelConfig,
) -> None:
    """Commit the executor's exact artifact reference once, including invalid answers.

    Trusted internal caller only; never accept a reference/hash from an API client or
    recover it by trusting the artifact's own envelope. No upsert, retry or deletion on
    uncertain COMMIT. The immutable artifact and permanent claim survive every failure.
    Registration binds invocation evidence, not current document/generation acceptance.
    """
    with session_factory.begin() as session:
        claim = session.get(VisionInvocationClaim, artifact.attempt_id)
        if (
            claim is None
            or claim.id != artifact.attempt_id
            or claim.project_id != source.project_id
            or claim.binding_sha256 != prepared.binding_sha256
        ):
            raise ValueError("vision reference claim mismatch")
        _matching_ledger(session, artifact, prepared, source, config, require_success=False)
        read_vision_attempt(
            storage, artifact, prepared=prepared, source=source, current=current, config=config
        )
        session.add(
            VisionArtifactReference(
                attempt_id=artifact.attempt_id,
                project_id=source.project_id,
                document_id=source.document_id,
                generation_id=source.generation_id,
                original_sha256=source.original_sha256,
                binding_sha256=prepared.binding_sha256,
                storage_key=artifact.key,
                sha256=artifact.sha256,
                size_bytes=artifact.size_bytes,
            )
        )


def read_registered_vision_attempt(
    session: Session,
    storage: Storage,
    attempt_id: UUID,
    *,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    config: ModelConfig,
) -> VisionValidation:
    """Load hash/key/size from the DB, then revalidate successful invocation evidence.

    Caller still needs fresh, transactionally fenced source and fields before publishing.
    This read performs no model call and does not refresh a stale source snapshot itself.
    """
    if not isinstance(attempt_id, UUID):
        raise ValueError("invalid vision attempt identity")
    row = session.get(VisionArtifactReference, attempt_id)
    if (
        row is None
        or row.attempt_id != attempt_id
        or row.project_id != source.project_id
        or row.document_id != source.document_id
        or row.generation_id != source.generation_id
        or row.original_sha256 != source.original_sha256
        or row.binding_sha256 != prepared.binding_sha256
    ):
        raise ValueError("vision artifact reference mismatch")
    artifact = VisionArtifact(row.storage_key, row.sha256, row.size_bytes, attempt_id)
    return read_ledgered_vision_attempt(
        session, storage, artifact, prepared=prepared, source=source, current=current, config=config
    )
