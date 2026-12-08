"""One-shot durable local vision ledger identity; no invocation or publication.

The attempt UUID is shared with its immutable artifact. Provenance lives in the
existing append-only ledger config, without changing ModelConfig or research calls.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal
from threading import Lock
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.models import VisionInvocationClaim
from qurylys.db.research_models import LlmCallLedger
from qurylys.extraction.models import ExtractedField
from qurylys.extraction.vision.source import PreparedVision, VisionSource, validate_prepared_vision
from qurylys.extraction.vision.stage import PROMPT_VERSION, VisionValidation
from qurylys.inference.base import CallPurpose, LedgerEntry, ModelConfig
from qurylys.inference.vision import _validate_config
from qurylys.jobs.vision_artifacts import VisionArtifact, read_vision_attempt
from qurylys.storage.base import Storage


def _config(config: ModelConfig, prepared: PreparedVision) -> dict[str, object]:
    _validate_config(config)
    if not config.model_id.strip() or not config.model_version or not config.model_version.strip():
        raise ValueError("explicit vision model identity/version required")
    return {
        **config.model_dump(mode="json"),
        "vision_attempt": {
            "version": "vision-ledger-1.0.0",
            "document_id": str(prepared.source.document_id),
            "generation_id": str(prepared.source.generation_id),
            "owner_job_id": str(prepared.source.owner_job_id),
            "owner_attempt_id": str(prepared.source.owner_attempt_id),
            "original_sha256": prepared.source.original_sha256,
            "binding_sha256": prepared.binding_sha256,
            "source_version": prepared.source_version,
            "render_version": prepared.render_version,
            "prompt_version": PROMPT_VERSION,
            "protocol_version": prepared.request.protocol_version,
        },
    }


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


class VisionAttemptLedger:
    """One guard invocation, one independently committed ledger row, no write replay.

    Construct with verified inputs before calling the guard. A write/commit error is
    uncertain: this instance stays consumed and cannot overwrite/retry the attempt.
    A future caller must inspect durable state rather than repeat the model call.
    """

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        attempt_id: UUID,
        prepared: PreparedVision,
        source: VisionSource,
        current: Sequence[ExtractedField],
        config: ModelConfig,
    ) -> None:
        if not isinstance(attempt_id, UUID):
            raise ValueError("invalid vision attempt identity")
        if (
            validate_prepared_vision(prepared, source, current, None).error
            == "stale_source_binding"
        ):
            raise ValueError("stale vision source binding")
        self._sf = session_factory
        self._id = attempt_id
        self._project = source.project_id
        # Snapshot nested dictionaries; later caller mutations must not rewrite provenance.
        self._config = _canonical(_config(config, prepared))
        self._binding = prepared.binding_sha256
        self._model_config = _canonical(config.model_dump(mode="json"))
        self._consumed = False
        self._lock = Lock()

    def claim_invocation(self) -> None:
        """Commit permanent UUID admission before constructing a model client.

        Conflict, DB errors and uncertain COMMIT all refuse HTTP. Never delete,
        expire or automatically retry this claim: the provider cannot acknowledge
        whether a disconnected/terminated invocation executed. Claims contain no
        document text, model output or credentials. A claim is not a result ledger.
        """
        with self._sf.begin() as session:
            self.claim_in_transaction(session)

    def claim_in_transaction(self, session: Session) -> None:
        """Append admission under caller-owned fresh input locks; caller must commit.

        No nested transaction or HTTP. An uncertain caller COMMIT must not replay.
        """
        admitted = session.execute(
            insert(VisionInvocationClaim)
            .values(id=self._id, project_id=self._project, binding_sha256=self._binding)
            .on_conflict_do_nothing(index_elements=[VisionInvocationClaim.id])
            .returning(VisionInvocationClaim.id)
        ).scalar_one_or_none()
        if admitted is None:
            raise ValueError("vision invocation already claimed")
        # Pre-claim releases/direct ledger writers may already own this UUID.
        # Refuse before HTTP even though they have no row in the new claim table.
        if session.scalar(select(LlmCallLedger.id).where(LlmCallLedger.id == self._id)):
            raise ValueError("vision invocation already ledgered")

    def record(self, entry: LedgerEntry) -> None:
        with self._lock:
            if self._consumed:
                raise ValueError("vision ledger attempt already consumed")
            self._consumed = True
        if (
            entry.purpose != CallPurpose.EXTRACTION
            or entry.is_hosted
            or entry.project_id != str(self._project)
            or entry.experiment_run_id is not None
            or entry.model_call_id is not None
            or entry.attempt_no != 1
            or _canonical(entry.config.model_dump(mode="json")) != self._model_config
        ):
            raise ValueError("vision ledger invocation mismatch")
        row = LlmCallLedger(
            id=self._id,
            purpose=entry.purpose.value,
            project_id=self._project,
            provider=entry.config.provider,
            model_id=entry.config.model_id,
            is_hosted=False,
            attempt_no=1,
            outcome=entry.outcome,
            failure_kind=entry.failure_kind.value if entry.failure_kind else None,
            error=entry.error,
            input_tokens=entry.input_tokens,
            output_tokens=entry.output_tokens,
            cost_usd=entry.cost_usd,
            latency_ms=entry.latency_ms,
            config=json.loads(self._config),
        )
        with self._sf.begin() as session:
            session.add(row)

    def hosted_spend_usd(self) -> Decimal:
        # This writer cannot admit hosted entries and is used only by the local guard.
        return Decimal(0)


def read_ledgered_vision_attempt(
    session: Session,
    storage: Storage,
    artifact: VisionArtifact,
    *,
    prepared: PreparedVision,
    source: VisionSource,
    current: Sequence[ExtractedField],
    config: ModelConfig,
) -> VisionValidation:
    """Require a matching successful local extraction ledger before reading candidates.

    Session and artifact reference must come from trusted application state. This does
    not lock current document/generation/fields or publish anything. The shared UUID
    and request digest bind invocation provenance, not independently certified model
    identity or raw-answer authenticity. Publication must persist the trusted artifact
    reference and retain the source/generation fence through transaction commit.
    """
    _matching_ledger(session, artifact, prepared, source, config, require_success=True)
    return read_vision_attempt(
        storage, artifact, prepared=prepared, source=source, current=current, config=config
    )


def _matching_ledger(
    session: Session,
    artifact: VisionArtifact,
    prepared: PreparedVision,
    source: VisionSource,
    config: ModelConfig,
    *,
    require_success: bool,
) -> None:
    row = session.get(LlmCallLedger, artifact.attempt_id)
    if (
        row is None
        or row.id != artifact.attempt_id
        or row.project_id != source.project_id
        or row.purpose != "extraction"
        or row.is_hosted is not False
        or row.model_call_id is not None
        or row.experiment_run_id is not None
        or row.attempt_no != 1
        or row.outcome not in ("ok", "model_failure")
        or (require_success and row.outcome != "ok")
        or (row.outcome == "ok" and (row.failure_kind is not None or row.error is not None))
        or (row.outcome == "model_failure" and row.failure_kind != "model")
        or row.provider != config.provider
        or row.model_id != config.model_id
        or _canonical(row.config) != _canonical(_config(config, prepared))
    ):
        raise ValueError("vision ledger provenance mismatch")
