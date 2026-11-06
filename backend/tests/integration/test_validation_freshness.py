"""A correction/reprocess during evaluation must not publish stale conclusions."""

import uuid

import pytest
from sqlalchemy import func, select
from test_boq_pipeline import process_boq

from qurylys.db.models import ExtractedField, FieldReview, ProcessingJob, ValidationFinding
from qurylys.validation import service

pytestmark = pytest.mark.integration


def _mutating_evaluate(session_factory, doc_id, mutation, *, times):
    """Wrap evaluate(): a concurrent writer commits an input change `times` times (first calls)."""
    original = service.evaluate
    state = {"calls": 0}

    def evaluate_and_change(*args):
        result = original(*args)
        state["calls"] += 1
        if state["calls"] > times:
            return result
        with session_factory() as writer:
            job = writer.scalar(
                select(ProcessingJob).where(ProcessingJob.document_id == uuid.UUID(doc_id))
            )
            if mutation == "run":
                # Equivalent source-identity change to a new current extraction; no
                # fabricated model output is created by the test.
                job.current_run_id = None
            else:
                field = writer.scalar(
                    select(ExtractedField).where(
                        ExtractedField.extraction_run_id == job.current_run_id
                    )
                )
                writer.add(
                    FieldReview(
                        document_id=uuid.UUID(doc_id),
                        field_name=field.field_name,
                        extracted_field_id=field.id,
                        seq=state["calls"],
                        action="reject",
                        resulting_value=None,
                        reviewer="synthetic concurrent reviewer",
                    )
                )
            writer.commit()
        return result

    return original, evaluate_and_change, state


def _setup(client, project_id, session_factory, storage):
    doc_id, _ = process_boq(
        client, project_id, session_factory, storage, "contract_ru", doc_type="contract"
    )
    return doc_id


def test_one_concurrent_edit_is_absorbed_by_retry_with_fresh_snapshot(
    client, project_id, session_factory, storage, monkeypatch
):
    doc_id = _setup(client, project_id, session_factory, storage)
    original, mutating, state = _mutating_evaluate(session_factory, doc_id, "review", times=1)
    monkeypatch.setattr(service, "evaluate", mutating)
    with session_factory() as session:
        run = service.run_validation(session, uuid.UUID(project_id))
        assert run.status == "completed" and run.error is None
        assert state["calls"] == 2  # stale once, then evaluated against the fresh snapshot
        manifest = run.counts["input_manifest"]
        assert any(item[2] == 1 for item in manifest["reviews"])  # fresh snapshot saw the edit
    monkeypatch.setattr(service, "evaluate", original)


def test_two_retries_then_stale_inputs_error_code(
    client, project_id, session_factory, storage, monkeypatch
):
    doc_id = _setup(client, project_id, session_factory, storage)
    original, mutating, state = _mutating_evaluate(session_factory, doc_id, "review", times=99)
    monkeypatch.setattr(service, "evaluate", mutating)
    with session_factory() as session:
        run = service.run_validation(session, uuid.UUID(project_id))
        assert run.status == "failed"
        assert run.error.startswith("stale_inputs:")
        assert state["calls"] == 3  # 1 + exactly 2 retries
        assert (
            session.scalar(
                select(func.count())
                .select_from(ValidationFinding)
                .where(ValidationFinding.validation_run_id == run.id)
            )
            == 0
        )
    # The API tells the UI this is a data race, not a rule failure.
    from qurylys.api.v1.findings import _run_out

    assert _run_out(run).error_code == "stale_inputs"
    monkeypatch.setattr(service, "evaluate", original)
    with session_factory() as session:
        run = service.run_validation(session, uuid.UUID(project_id))
        assert run.status == "completed"
        assert _run_out(run).error_code is None


def test_generic_failure_keeps_its_own_error_not_stale_code(
    client, project_id, session_factory, storage, monkeypatch
):
    _setup(client, project_id, session_factory, storage)

    def boom(*_args):
        raise RuntimeError("rule engine exploded")

    monkeypatch.setattr(service, "evaluate", boom)
    with session_factory() as session:
        run = service.run_validation(session, uuid.UUID(project_id))
        assert run.status == "failed" and run.error.startswith("RuntimeError:")
    from qurylys.api.v1.findings import _run_out

    assert _run_out(run).error_code is None


@pytest.mark.parametrize("mutation", ["run"])
def test_source_identity_change_is_rejected_before_findings_publish(
    client, project_id, session_factory, storage, monkeypatch, mutation
):
    doc_id = _setup(client, project_id, session_factory, storage)
    _original, mutating, _state = _mutating_evaluate(session_factory, doc_id, mutation, times=1)
    monkeypatch.setattr(service, "evaluate", mutating)
    with session_factory() as session:
        run = service.run_validation(session, uuid.UUID(project_id))
        # The retry re-reads the changed (now stable) state; the pre-change evaluation
        # was never published, and the run records the post-change manifest.
        assert run.status == "completed" and run.error is None
        manifest = run.counts["input_manifest"]
        assert [d[2] for d in manifest["documents"] if d[0] == doc_id] == [""]
