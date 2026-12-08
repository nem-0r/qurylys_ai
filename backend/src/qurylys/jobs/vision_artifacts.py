"""Immutable local vision attempt evidence. No model calls or extraction publication.

A stored attempt is not an accepted extraction. The job publisher must still fence the
current generation transactionally before referencing it. Uncertain writes are retained.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from uuid import UUID

from qurylys.extraction.models import ExtractedField
from qurylys.extraction.vision.source import (
    PreparedVision,
    VisionSource,
    validate_prepared_vision,
)
from qurylys.extraction.vision.stage import PROMPT_VERSION, VALIDATION_VERSION, VisionValidation
from qurylys.inference.base import LlmResponse, ModelConfig
from qurylys.inference.openai_compat import OpenAICompatResponse
from qurylys.inference.vision import _validate_config
from qurylys.storage.base import Storage

ARTIFACT_VERSION = "vision-attempt-1.1.0"
MAX_RAW_BYTES = 128 * 1024
MAX_ARTIFACT_BYTES = 16 * 1024 * 1024


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate vision answer key")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError("non-JSON vision answer constant")


@dataclass(frozen=True)
class VisionArtifact:
    key: str
    sha256: str
    size_bytes: int
    attempt_id: UUID


def persist_vision_attempt(
    storage: Storage,
    *,
    attempt_id: UUID,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    config: ModelConfig,
    response: LlmResponse,
) -> VisionArtifact:
    """Save one complete bounded envelope by atomic no-clobber original promotion.

    Caller supplies a freshly read source/field snapshot, a unique attempt/ledger UUID
    and the exact invocation config. Model version is caller-recorded provenance, not
    independently certified model identity. Never truncates raw output or retries writes.
    Invalid JSON is retained as a failed answer; provider-supplied parsed data cannot
    override the raw answer. No original PDF bytes or filesystem paths are duplicated.
    """
    payload, _ = _attempt_payload(
        attempt_id=attempt_id,
        prepared=prepared,
        source=source,
        current=current,
        config=config,
        response=response,
        recorded_at=datetime.now(UTC).isoformat(),
    )
    content = _encode(payload)
    if len(content) > MAX_ARTIFACT_BYTES:
        raise ValueError("vision artifact byte limit exceeded")
    key = _artifact_key(source, attempt_id)
    staged = storage.stage([content], max_bytes=MAX_ARTIFACT_BYTES)
    try:
        storage.promote(staged, "originals", key)
    finally:
        # Only the leased staging file may be removed. A possibly promoted destination
        # must survive even if promotion raised after its atomic link succeeded.
        storage.discard(staged)
    return VisionArtifact(key, hashlib.sha256(content).hexdigest(), len(content), attempt_id)


def _encode(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()


def _artifact_key(source: VisionSource, attempt_id: UUID) -> str:
    return f"vision_attempts/{source.project_id}/{source.document_id}/{attempt_id}.json"


def _attempt_payload(
    *,
    attempt_id: UUID,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    config: ModelConfig,
    response: LlmResponse,
    recorded_at: str,
) -> tuple[dict[str, object], VisionValidation]:
    if not isinstance(attempt_id, UUID):
        raise ValueError("invalid vision attempt identity")
    _validate_config(config)
    if not config.model_id.strip() or not config.model_version or not config.model_version.strip():
        raise ValueError("explicit vision model identity/version required")
    if len(response.raw_text.encode("utf-8")) > MAX_RAW_BYTES:
        raise ValueError("vision raw response byte limit exceeded")
    parsed = None
    try:
        value = json.loads(
            response.raw_text, object_pairs_hook=_unique_object, parse_constant=_invalid_constant
        )
        if isinstance(value, dict):
            parsed = value
    except (ValueError, RecursionError):
        pass
    validation = validate_prepared_vision(prepared, source, current, parsed)
    if validation.error == "stale_source_binding":
        raise ValueError("stale vision source binding")
    if response.finish_reason not in (None, "stop"):
        validation.fields.clear()
        validation.error = "incomplete_model_response"
    payload: dict[str, object] = {
        "artifact_version": ARTIFACT_VERSION,
        "attempt_id": str(attempt_id),
        "recorded_at": recorded_at,
        "publication": "unpublished_attempt",
        "source": {k: str(v) for k, v in asdict(source).items()},
        "source_version": prepared.source_version,
        "render_version": prepared.render_version,
        "prompt_version": PROMPT_VERSION,
        "validation_version": VALIDATION_VERSION,
        "binding_sha256": prepared.binding_sha256,
        "request": prepared.request.model_dump(mode="json"),
        "pages": [asdict(page) for page in prepared.pages],
        "current_fields": [item.model_dump(mode="json") for item in current],
        "model_config": config.model_dump(mode="json"),
        "response": response.model_dump(mode="json"),
        "validation": asdict(validation),
    }
    return payload, validation


def read_vision_attempt(
    storage: Storage,
    artifact: VisionArtifact,
    *,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    config: ModelConfig,
) -> VisionValidation:
    """Bounded single read, trusted-reference integrity check and raw-answer revalidation.

    Artifact hash/size/identity and invocation config must come from trusted caller state,
    not the file being read. The caller supplies fresh source/fields and the exact prepared
    snapshot. Stored candidates are never trusted. This neither certifies ledger provenance
    nor locks/publishes a generation; the future DB publisher must still do both.
    """
    if (
        not isinstance(artifact.attempt_id, UUID)
        or artifact.key != _artifact_key(source, artifact.attempt_id)
        or type(artifact.size_bytes) is not int
        or not 0 < artifact.size_bytes <= MAX_ARTIFACT_BYTES
        or not re.fullmatch(r"[0-9a-f]{64}", artifact.sha256)
    ):
        raise ValueError("invalid vision artifact reference")
    with storage.open("originals", artifact.key) as stream:
        content = stream.read(artifact.size_bytes + 1)
    if (
        len(content) != artifact.size_bytes
        or hashlib.sha256(content).hexdigest() != artifact.sha256
    ):
        raise ValueError("vision artifact integrity mismatch")
    try:
        data = json.loads(
            content, object_pairs_hook=_unique_object, parse_constant=_invalid_constant
        )
        if not isinstance(data, dict):
            raise ValueError("object required")
        recorded_at = data["recorded_at"]
        if (
            not isinstance(recorded_at, str)
            or datetime.fromisoformat(recorded_at).utcoffset() is None
        ):
            raise ValueError("timestamp required")
        response_data = data["response"]
        response_type = (
            OpenAICompatResponse
            if isinstance(response_data, dict)
            and {"response_mode", "schema_fallback_used"} & response_data.keys()
            else LlmResponse
        )
        response = response_type.model_validate(response_data)
        expected, validation = _attempt_payload(
            attempt_id=artifact.attempt_id,
            prepared=prepared,
            source=source,
            current=current,
            config=config,
            response=response,
            recorded_at=recorded_at,
        )
        # Canonical JSON comparison also distinguishes booleans from integers. Require
        # the complete supported envelope; unknown fields/versions need explicit migration.
        if _encode(data) != _encode(expected):
            raise ValueError("envelope mismatch")
    except (ValueError, TypeError, KeyError, RecursionError):
        # Pydantic/JSON errors can include private input; never return their text.
        raise ValueError("invalid or stale vision artifact envelope") from None
    return validation
