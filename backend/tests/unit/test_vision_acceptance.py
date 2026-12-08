"""Durable historical admission; synthetic guards, real SQLite transaction checks."""

from contextlib import contextmanager
from dataclasses import FrozenInstanceError, replace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from test_vision_publication import admission as admission  # reuse actual artifact/source fixture
from test_vision_publication import guard

from qurylys.db.models import VisionCandidateAcceptance
from qurylys.extraction.vision.stage import VALIDATION_VERSION, VisionValidation
from qurylys.jobs import vision_acceptance as acceptance


@pytest.fixture
def ready(admission):
    session = admission[2]
    original_get = session.get.side_effect
    session.get.side_effect = lambda model, ident, **kw: (
        None if model is VisionCandidateAcceptance else original_get(model, ident)
    )
    session.add.reset_mock()
    return admission


def accept(ready):
    attempt, sf, *_ = ready
    return acceptance.accept_vision_candidates(
        sf,
        attempt[0],
        attempt[1]["attempt_id"],
        **{k: v for k, v in attempt[1].items() if k not in ("attempt_id", "response")},
    )


def read(ready, **changes):
    _, sf, *_ = ready
    kw = ready[0][1]
    return acceptance.read_vision_acceptance(
        sf,
        kw["attempt_id"],
        **dict(
            project_id=kw["source"].project_id,
            document_id=kw["source"].document_id,
        )
        | changes,
    )


def test_receipt_commits_names_only_and_preserves_inputs(ready):
    attempt, sf, session, *_ = ready
    raw_before = {p: p.read_bytes() for p in attempt[0]._root.rglob("*") if p.is_file()}
    returned = accept(ready)
    assert returned.field_names == ("contract_number",)
    assert returned.validation_version == VALIDATION_VERSION
    assert returned.generation_id == attempt[1]["source"].generation_id
    assert returned.binding_sha256 == attempt[1]["prepared"].binding_sha256
    assert "Q-105" not in repr(returned)
    with pytest.raises(FrozenInstanceError):
        returned.field_names = ()
    assert {p: p.read_bytes() for p in raw_before} == raw_before
    session.add.assert_called_once()
    row = session.add.call_args.args[0]
    assert isinstance(row, VisionCandidateAcceptance)
    assert row.field_names == ["contract_number"]
    assert "Q-105" not in str(row.__dict__)
    sf.begin.return_value.__exit__.assert_called_with(None, None, None)
    session.commit.assert_not_called()  # guard retains transaction ownership


@pytest.mark.parametrize("phase", ["begin", "add", "flush", "commit"])
def test_failure_or_uncertain_commit_propagates_without_replay(ready, phase):
    _, sf, session, *_ = ready
    before = sf.begin.call_count
    if phase == "begin":
        sf.begin.side_effect = OSError("synthetic begin")
    elif phase == "commit":
        sf.begin.return_value.__exit__.side_effect = OSError("uncertain COMMIT")
    else:
        getattr(session, phase).side_effect = OSError(f"synthetic {phase}")
    with pytest.raises(OSError):
        accept(ready)
    assert sf.begin.call_count == before + 1
    assert session.add.call_count <= 1


def test_duplicate_admission_is_refused_without_insert(ready):
    session = ready[2]
    original_get = session.get.side_effect
    session.get.side_effect = lambda model, ident, **kw: (
        VisionCandidateAcceptance(attempt_id=ident)
        if model is VisionCandidateAcceptance
        else original_get(model, ident)
    )
    with pytest.raises(ValueError, match="already exists"):
        accept(ready)
    session.add.assert_not_called()


@pytest.mark.parametrize(
    "change", ["empty", "duplicate", "unsupported", "found", "type", "method", "review"]
)
def test_invalid_admission_cannot_create_receipt(ready, monkeypatch, change):
    with guard(ready) as (_, validated):
        candidate = validated.fields[0]
    ready[2].add.reset_mock()
    if change == "empty":
        validated.fields.clear()
    elif change == "duplicate":
        validated.fields.append(candidate)
    else:
        values = {
            "unsupported": {"field_name": "unsupported"},
            "found": {"field_name": "currency"},
            "type": {"value_type": "decimal"},
            "method": {"method": "llm"},
            "review": {"requires_review": False},
        }
        validated.fields[0] = replace(candidate, **values[change])

    # Simulate a future guard regression; the receipt boundary must still refuse.
    @contextmanager
    def fake_guard(*_, **__):
        yield ready[2], validated

    monkeypatch.setattr(acceptance, "guard_current_vision_attempt", fake_guard)
    with pytest.raises(ValueError, match="acceptance refused"):
        accept(ready)
    ready[2].add.assert_not_called()


def test_stale_current_state_never_creates_receipt(ready):
    ready[4].archived_at = "synthetic archived"
    with pytest.raises(ValueError, match="current document mismatch"):
        accept(ready)
    ready[2].add.assert_not_called()


def test_caller_mutation_after_admission_cannot_change_receipt_inputs(ready, monkeypatch):
    real_guard = acceptance.guard_current_vision_attempt
    kw = ready[0][1]
    binding = kw["prepared"].binding_sha256

    @contextmanager
    def changed_caller(*args, **kwargs):
        assert kwargs["prepared"] is not kw["prepared"]
        assert kwargs["config"] is not kw["config"]
        with real_guard(*args, **kwargs) as admitted:
            kw["current"].clear()
            kw["prepared"].pages[0]._segs.clear()
            kw["config"].extra["changed"] = True
            yield admitted

    monkeypatch.setattr(acceptance, "guard_current_vision_attempt", changed_caller)
    receipt = accept(ready)
    assert receipt.field_names == ("contract_number",)
    assert receipt.binding_sha256 == binding


def test_metadata_read_needs_no_storage_model_or_current_state(ready):
    receipt = accept(ready)
    row = ready[2].add.call_args.args[0]
    ready[2].get.side_effect = lambda *_, **__: row
    ready[2].add.reset_mock()
    ready[2].scalar.side_effect = AssertionError("historical read is metadata only")
    assert read(ready) == receipt
    ready[2].add.assert_not_called()


@pytest.mark.parametrize("scope", ["project_id", "document_id"])
def test_metadata_read_cannot_cross_scope(ready, scope):
    accept(ready)
    row = ready[2].add.call_args.args[0]
    ready[2].get.side_effect = lambda *_, **__: row
    with pytest.raises(ValueError, match="scope mismatch"):
        read(ready, **{scope: uuid4()})


def test_metadata_read_missing_is_not_fabricated_success(ready):
    assert read(ready) is None
    ready[2].add.assert_not_called()


@pytest.mark.parametrize("value", ["not-a-uuid", None])
def test_invalid_read_identity_refuses_before_database(ready, value):
    before = ready[1].begin.call_count
    with pytest.raises(ValueError, match="invalid vision acceptance identity"):
        read(ready, project_id=value)
    assert ready[1].begin.call_count == before


def test_sqlite_commit_rollback_uniqueness_and_lost_ack_recovery(ready, tmp_path, monkeypatch):
    """Real SQL transactions, not PostgreSQL advisory locks/FKs/append-only triggers."""
    with guard(ready) as (_, validated):
        assert isinstance(validated, VisionValidation)
    engine = create_engine(f"sqlite:///{tmp_path / 'acceptance.db'}")
    VisionCandidateAcceptance.__table__.create(engine)
    sf = sessionmaker(engine)
    ready = (ready[0], sf, *ready[2:])
    fail = True

    @contextmanager
    def transactional_guard(*_, **__):
        with sf.begin() as session:
            yield session, validated
            if fail:
                raise OSError("synthetic precommit failure")

    monkeypatch.setattr(acceptance, "guard_current_vision_attempt", transactional_guard)
    try:
        with pytest.raises(OSError):
            accept(ready)
        assert read(ready) is None  # flushed row actually rolled back
        fail = False

        @contextmanager
        def lost_ack_guard(*args, **kwargs):
            with transactional_guard(*args, **kwargs) as admission:
                yield admission
            raise OSError("COMMIT succeeded, acknowledgement lost")

        monkeypatch.setattr(acceptance, "guard_current_vision_attempt", lost_ack_guard)
        with pytest.raises(OSError, match="acknowledgement lost"):
            accept(ready)
        recovered = read(ready)
        assert recovered.field_names == ("contract_number",)
        # A duplicate cannot create another receipt, even if the app precheck is bypassed.
        with sf() as db:
            row = db.scalars(select(VisionCandidateAcceptance)).one()
            duplicate = {
                col.name: getattr(row, col.name)
                for col in VisionCandidateAcceptance.__table__.columns
            }
        with pytest.raises(IntegrityError), sf.begin() as db:
            db.add(VisionCandidateAcceptance(**duplicate))
            db.flush()
        assert read(ready) == recovered
    finally:
        engine.dispose()
