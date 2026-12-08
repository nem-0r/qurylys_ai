"""Actual PostgreSQL durability/identity checks; synthetic PDF, no provider calls."""

import hashlib
from uuid import UUID, uuid4

import pytest
from conftest import make_pdf
from sqlalchemy.exc import IntegrityError

from qurylys.db.research_models import LlmCallLedger
from qurylys.extraction.models import ExtractedField
from qurylys.extraction.vision.source import VisionSource, prepare_vision_source
from qurylys.inference.base import CallPurpose, LedgerEntry, LlmResponse, ModelConfig
from qurylys.jobs.vision_artifacts import persist_vision_attempt
from qurylys.jobs.vision_ledger import VisionAttemptLedger, read_ledgered_vision_attempt

pytestmark = pytest.mark.integration


def test_independent_commit_identity_and_no_duplicate(
    session_factory,
    project_id,
    storage,
    tmp_path,
):
    content = make_pdf("Contract Q-105")
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(content)
    source = VisionSource(UUID(project_id), uuid4(), uuid4(), hashlib.sha256(content).hexdigest())
    current = [ExtractedField.not_found("contract_number", "string")]
    config = ModelConfig(provider="ollama", model_id="synthetic-only", model_version="test-v1")
    prepared = prepare_vision_source(path, source, current, [(1, None)])
    attempt_id = uuid4()
    kwargs = dict(
        attempt_id=attempt_id, prepared=prepared, source=source, current=current, config=config
    )
    entry = LedgerEntry(
        purpose=CallPurpose.EXTRACTION,
        config=config,
        is_hosted=False,
        project_id=project_id,
        outcome="ok",
    )
    VisionAttemptLedger(session_factory, **kwargs).record(entry)
    # Historical attempts without claims must still refuse before any HTTP.
    with pytest.raises(ValueError, match="already ledgered"):
        VisionAttemptLedger(session_factory, **kwargs).claim_invocation()
    with session_factory() as session:
        assert (
            session.get(LlmCallLedger, attempt_id).config["vision_attempt"]["binding_sha256"]
            == prepared.binding_sha256
        )
        session.rollback()
    # Reconstructed writers cannot bypass the database's immutable UUID identity.
    with pytest.raises(IntegrityError):
        VisionAttemptLedger(session_factory, **kwargs).record(entry)
    artifact = persist_vision_attempt(
        storage,
        **kwargs,
        response=LlmResponse(raw_text='{"contract_number":"Q-105"}', latency_ms=0),
    )
    with session_factory() as session:
        result = read_ledgered_vision_attempt(
            session, storage, artifact, **{k: v for k, v in kwargs.items() if k != "attempt_id"}
        )
        assert result.fields[0].model_value == "Q-105"


def test_concurrent_claims_admit_once_and_survive_caller_rollback(
    session_factory, project_id, tmp_path
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from qurylys.db.models import VisionInvocationClaim

    content = make_pdf("Contract Q-105")
    path = tmp_path / "claim.pdf"
    path.write_bytes(content)
    source = VisionSource(UUID(project_id), uuid4(), uuid4(), hashlib.sha256(content).hexdigest())
    current = [ExtractedField.not_found("contract_number", "string")]
    config = ModelConfig(provider="ollama", model_id="synthetic-only", model_version="test-v1")
    prepared = prepare_vision_source(path, source, current, [(1, None)])
    attempt_id = uuid4()
    kwargs = dict(
        attempt_id=attempt_id, prepared=prepared, source=source, current=current, config=config
    )
    barrier = Barrier(2)

    def claim():
        writer = VisionAttemptLedger(session_factory, **kwargs)
        barrier.wait(timeout=5)
        try:
            writer.claim_invocation()
            return "admitted"
        except ValueError as exc:
            assert str(exc) == "vision invocation already claimed"
            return "refused"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: claim(), range(2)))
    assert sorted(outcomes) == ["admitted", "refused"]
    with session_factory() as session:
        row = session.get(VisionInvocationClaim, attempt_id)
        assert row.binding_sha256 == prepared.binding_sha256
        session.rollback()
    with pytest.raises(ValueError, match="already claimed"):
        VisionAttemptLedger(session_factory, **kwargs).claim_invocation()


def test_joined_executor_registers_immutable_reference(
    session_factory, project_id, storage, tmp_path
):
    import httpx
    from sqlalchemy import select, text
    from sqlalchemy.exc import DBAPIError

    from qurylys.db.models import VisionArtifactReference
    from qurylys.jobs.vision_attempt import LocalVisionAttempt
    from qurylys.jobs.vision_reference import read_registered_vision_attempt

    content = make_pdf("Contract Q-105")
    path = tmp_path / "registered.pdf"
    path.write_bytes(content)
    # Evidence registration does not assert a published document/extraction generation.
    source = VisionSource(UUID(project_id), uuid4(), uuid4(), hashlib.sha256(content).hexdigest())
    current = [ExtractedField.not_found("contract_number", "string")]
    prepared = prepare_vision_source(path, source, current, [(1, None)])
    config = ModelConfig(provider="ollama", model_id="synthetic-only", model_version="test-v1")
    attempt_id = uuid4()
    requests = []

    def reply(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": '{"contract_number":"Q-105"}'},
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    artifact = LocalVisionAttempt(
        session_factory,
        storage,
        attempt_id=attempt_id,
        prepared=prepared,
        source=source,
        current=current,
        config=config,
        base_url="http://127.0.0.1:11434/v1",
        transport=httpx.MockTransport(reply),
    ).execute()
    with session_factory() as session:
        row = session.get(VisionArtifactReference, attempt_id)
        assert row.sha256 == artifact.sha256 and row.storage_key == artifact.key
        assert (
            read_registered_vision_attempt(
                session,
                storage,
                attempt_id,
                prepared=prepared,
                source=source,
                current=current,
                config=config,
            )
            .fields[0]
            .model_value
            == "Q-105"
        )
        session.rollback()
    # Actual PostgreSQL triggers must reject all ordinary mutations.
    for statement in (
        "UPDATE vision_artifact_reference SET sha256 = 'changed' WHERE attempt_id = :id",
        "DELETE FROM vision_artifact_reference WHERE attempt_id = :id",
        "TRUNCATE vision_artifact_reference",
    ):
        with pytest.raises(DBAPIError), session_factory.begin() as session:
            session.execute(text(statement), {"id": attempt_id})
    with session_factory() as session:
        assert session.scalars(select(VisionArtifactReference)).one().sha256 == artifact.sha256
    assert len(requests) == 1
