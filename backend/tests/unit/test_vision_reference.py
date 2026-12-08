"""Trusted reference admission, failures and reads; no real models/PostgreSQL."""

from dataclasses import replace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
import test_vision_artifacts as artifacts
import test_vision_attempt as executors
import test_vision_ledger as ledgers
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.models import VisionArtifactReference, VisionInvocationClaim
from qurylys.db.research_models import LlmCallLedger
from qurylys.jobs.vision_artifacts import persist_vision_attempt
from qurylys.jobs.vision_reference import (
    read_registered_vision_attempt,
    register_vision_artifact,
)


@pytest.fixture
def attempt(tmp_path):
    return artifacts.attempt.__wrapped__(tmp_path)


def setup_reference(attempt):
    storage, kw = attempt
    sf = MagicMock()
    ledgers.writer(sf, kw).record(ledgers.entry(kw))
    ledger = ledgers.saved(sf)
    claim = VisionInvocationClaim(
        id=kw["attempt_id"],
        project_id=kw["source"].project_id,
        binding_sha256=kw["prepared"].binding_sha256,
    )
    session = sf.begin.return_value.__enter__.return_value
    session.get.side_effect = lambda model, _: claim if model is VisionInvocationClaim else ledger
    artifact = persist_vision_attempt(storage, **kw)
    return sf, session, artifact, claim, ledger


def register(attempt, sf, artifact):
    register_vision_artifact(sf, attempt[0], artifact, **ledgers.read_kw(attempt[1]))


def read(attempt, session):
    return read_registered_vision_attempt(
        session, attempt[0], attempt[1]["attempt_id"], **ledgers.read_kw(attempt[1])
    )


def test_registered_read_uses_only_database_reference(attempt):
    sf, session, artifact, _, ledger = setup_reference(attempt)
    register(attempt, sf, artifact)
    row = session.add.call_args.args[0]
    assert isinstance(row, VisionArtifactReference)
    assert (row.storage_key, row.sha256, row.size_bytes) == (
        artifact.key,
        artifact.sha256,
        artifact.size_bytes,
    )
    assert "Q-105" not in str(row.__dict__)
    session.get.side_effect = lambda model, _: row if model is VisionArtifactReference else ledger
    result = read(attempt, session)
    assert result.fields[0].model_value == "Q-105"
    assert result.fields[0].requires_review is True


@pytest.mark.parametrize("change", ["missing", "id", "project_id", "binding_sha256"])
def test_unrelated_claim_refused_before_storage(attempt, change, monkeypatch):
    sf, session, artifact, claim, ledger = setup_reference(attempt)
    if change == "missing":
        session.get.side_effect = lambda model, _: (
            None if model is VisionInvocationClaim else ledger
        )
    else:
        setattr(claim, change, "0" * 64 if change == "binding_sha256" else uuid4())
    opened = MagicMock(side_effect=AssertionError("must refuse before artifact I/O"))
    monkeypatch.setattr(attempt[0], "open", opened)
    with pytest.raises(ValueError, match="claim mismatch"):
        register(attempt, sf, artifact)
    opened.assert_not_called()
    assert len(session.add.call_args_list) == 1  # prior ledger only


@pytest.mark.parametrize("change", ["missing", "config", "project_id", "outcome"])
def test_unrelated_ledger_cannot_register(attempt, change):
    sf, session, artifact, claim, ledger = setup_reference(attempt)
    if change == "missing":
        session.get.side_effect = lambda model, _: claim if model is VisionInvocationClaim else None
    else:
        setattr(
            ledger,
            change,
            {"config": {}, "project_id": uuid4(), "outcome": "infra_failure"}[change],
        )
    with pytest.raises(ValueError, match="ledger provenance mismatch"):
        register(attempt, sf, artifact)
    assert len(session.add.call_args_list) == 1


@pytest.mark.parametrize("change", ["sha256", "size_bytes", "key"])
def test_corrupt_artifact_cannot_register(attempt, change):
    sf, session, artifact, _, _ = setup_reference(attempt)
    artifact = replace(
        artifact,
        **{
            change: {
                "sha256": "0" * 64,
                "size_bytes": artifact.size_bytes + 1,
                "key": "untrusted.json",
            }[change],
        },
    )
    with pytest.raises(ValueError):
        register(attempt, sf, artifact)
    assert len(session.add.call_args_list) == 1


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "attempt_id",
        "project_id",
        "document_id",
        "generation_id",
        "original_sha256",
        "binding_sha256",
        "storage_key",
        "sha256",
        "size_bytes",
    ],
)
def test_registered_reference_mutation_never_yields_candidates(attempt, change):
    sf, session, artifact, _, ledger = setup_reference(attempt)
    register(attempt, sf, artifact)
    row = session.add.call_args.args[0]
    if change == "missing":
        row = None
    else:
        value = "0" * 64 if "sha256" in change else uuid4()
        if change == "storage_key":
            value = "untrusted.json"
        elif change == "size_bytes":
            value = artifact.size_bytes + 1
        setattr(row, change, value)
    session.get.side_effect = lambda model, _: row if model is VisionArtifactReference else ledger
    with pytest.raises(ValueError):
        read(attempt, session)


@pytest.mark.parametrize("phase", ["begin", "add", "commit"])
def test_reference_failure_preserves_raw_and_never_reinvokes(attempt, phase):
    requests = []
    executor, sf, transport = executors.invocation(
        attempt,
        lambda request: (
            requests.append(request),
            executors.reply(attempt[1]["response"].raw_text),
        )[1],
    )
    context = sf.begin.return_value
    session = context.__enter__.return_value
    if phase == "begin":
        sf.begin.side_effect = [context, context, OSError("synthetic registration begin")]
    elif phase == "add":
        session.add.side_effect = [None, OSError("synthetic reference insert")]
    else:
        context.__exit__.side_effect = [False, False, OSError("uncertain reference COMMIT")]
    with pytest.raises(OSError):
        executor.execute()
    paths = list(attempt[0]._root.rglob("*.json"))
    assert len(paths) == 1
    content = paths[0].read_bytes()
    with pytest.raises(ValueError, match="consumed"):
        executor.execute()
    assert paths[0].read_bytes() == content
    assert len(requests) == 1 and sf.begin.call_count == 3 and transport.closed


def test_invalid_answer_is_registered_but_never_read_as_success(attempt):
    executor, sf, _ = executors.invocation(attempt, lambda _: executors.reply("invalid JSON"))
    executor.execute()
    session = sf.begin.return_value.__enter__.return_value
    row = session.add.call_args.args[0]
    assert isinstance(row, VisionArtifactReference)
    ledger = ledgers.saved(sf)
    session.get.side_effect = lambda model, _: row if model is VisionArtifactReference else ledger
    with pytest.raises(ValueError, match="ledger provenance mismatch"):
        read(attempt, session)


def test_real_reference_transactions_and_uniqueness(attempt, tmp_path):
    """SQLite proves insert/rollback/uniqueness only; PG triggers/FKs need integration."""
    _, _, artifact, claim, ledger = setup_reference(attempt)
    engine = create_engine(f"sqlite:///{tmp_path / 'references.db'}")
    VisionArtifactReference.__table__.create(engine)

    class EvidenceSession(Session):
        def get(self, model, ident, **kwargs):
            if model is VisionInvocationClaim:
                return claim
            if model is LlmCallLedger:
                return ledger
            return super().get(model, ident, **kwargs)

    sf = sessionmaker(engine, class_=EvidenceSession)
    try:
        register(attempt, sf, artifact)
        with pytest.raises(IntegrityError):
            register(attempt, sf, artifact)
        with sf() as session:
            row = session.scalars(select(VisionArtifactReference)).one()
            assert row.sha256 == artifact.sha256
            assert read(attempt, session).fields[0].model_value == "Q-105"
    finally:
        engine.dispose()
