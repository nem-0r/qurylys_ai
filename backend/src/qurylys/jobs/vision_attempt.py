"""Explicit one-shot local vision invocation; no job dispatch or field publication."""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from threading import Lock
from uuid import UUID

import httpx
from sqlalchemy.orm import Session, sessionmaker

from qurylys.extraction.models import ExtractedField
from qurylys.extraction.vision.source import PreparedVision, VisionSource
from qurylys.inference.base import ModelConfig
from qurylys.inference.vision import _local_endpoint, build_guarded_vision_provider
from qurylys.jobs.vision_artifacts import VisionArtifact, persist_vision_attempt
from qurylys.jobs.vision_ledger import VisionAttemptLedger
from qurylys.jobs.vision_publication import guard_current_vision_inputs
from qurylys.jobs.vision_reference import register_vision_artifact
from qurylys.storage.base import Storage


class LocalVisionAttempt:
    """Capture exact inputs, then invoke/ledger/store once through this instance.

    Construction never opens an HTTP client or loads a model. Execution is explicit
    and needs the caller's approved local model configuration. No caller-supplied
    response/request can be substituted after admission. Failure (including uncertain
    ledger or storage writes) consumes the instance; do not reconstruct it to retry.

    A permanent database claim commits before client construction. Independent
    instances sharing that database cannot invoke the same UUID. Product wiring
    must still add transactional current-source/field publication fencing.
    """

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        storage: Storage,
        *,
        attempt_id: UUID,
        prepared: PreparedVision,
        source: VisionSource,
        current: Sequence[ExtractedField],
        config: ModelConfig,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._endpoint = _local_endpoint(base_url)
        # Frozen outer dataclasses/models still contain mutable dicts and page geometry.
        # Keep one private snapshot for the wire request, ledger and artifact alike.
        self._prepared, self._current, self._config = deepcopy((prepared, tuple(current), config))
        self._source = source
        self._id = attempt_id
        self._storage = storage
        self._sf = session_factory
        self._transport = transport
        self._ledger = VisionAttemptLedger(
            session_factory,
            attempt_id=attempt_id,
            prepared=self._prepared,
            source=source,
            current=self._current,
            config=self._config,
        )
        self._lock = Lock()
        self._consumed = False

    def execute(self) -> VisionArtifact:
        """One request, independently committed ledger, then complete immutable artifact.

        The returned artifact remains unpublished. A successful ledger survives failed
        artifact storage; uncertain storage retains possible promoted evidence. There is
        no automatic model retry, cleanup of immutable evidence or extraction DB write.
        """
        with self._lock:
            if self._consumed:
                raise ValueError("vision invocation already consumed")
            self._consumed = True
        if self._source.owner_job_id is None:
            self._ledger.claim_invocation()
        else:
            # The permanent UUID claim and fresh worker/source checks commit together.
            # Release DB locks before client construction; publication rechecks later.
            with guard_current_vision_inputs(
                self._sf, self._storage, source=self._source, current=self._current
            ) as session:
                self._ledger.claim_in_transaction(session)
        guard = build_guarded_vision_provider(
            self._config,
            self._ledger,
            base_url=self._endpoint,
            project_id=str(self._source.project_id),
            transport=self._transport,
        )
        try:
            response = guard.complete_structured(self._prepared.request)
        finally:
            guard.close()
        artifact = persist_vision_attempt(
            self._storage,
            attempt_id=self._id,
            prepared=self._prepared,
            source=self._source,
            current=self._current,
            config=self._config,
            response=response,
        )
        register_vision_artifact(
            self._sf,
            self._storage,
            artifact,
            prepared=self._prepared,
            source=self._source,
            current=self._current,
            config=self._config,
        )
        return artifact
