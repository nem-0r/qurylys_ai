"""A correction/reprocess during evaluation must not publish stale conclusions."""

import uuid

import pytest
from sqlalchemy import func, select
from test_boq_pipeline import process_boq

from qurylys.db.models import ExtractedField, FieldReview, ProcessingJob, ValidationFinding
from qurylys.validation import service

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("mutation", ["review", "run"])
def test_changed_snapshot_is_rejected_before_findings_publish(
    client, project_id, session_factory, storage, monkeypatch, mutation
):
    doc_id, _ = process_boq(
        client, project_id, session_factory, storage, "contract_ru", doc_type="contract"
    )
    original_evaluate = service.evaluate

    def evaluate_and_change(*args):
        result = original_evaluate(*args)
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
                        seq=1,
                        action="reject",
                        resulting_value=None,
                        reviewer="synthetic concurrent reviewer",
                    )
                )
            writer.commit()
        return result

    monkeypatch.setattr(service, "evaluate", evaluate_and_change)
    with session_factory() as session:
        run = service.run_validation(session, uuid.UUID(project_id))
        assert run.status == "failed"
        assert "StaleValidationInputs" in run.error
        assert (
            session.scalar(
                select(func.count())
                .select_from(ValidationFinding)
                .where(ValidationFinding.validation_run_id == run.id)
            )
            == 0
        )
    monkeypatch.setattr(service, "evaluate", original_evaluate)
    with session_factory() as session:
        run = service.run_validation(session, uuid.UUID(project_id))
        assert run.status == "completed"
        manifest = run.counts["input_manifest"]
        assert manifest["documents"][0][0] == doc_id
        if mutation == "review":
            assert manifest["reviews"][0][2] == 1


@pytest.mark.parametrize("mutation", ["review", "run"])
def test_writer_after_final_snapshot_waits_for_publication_commit(
    client, project_id, session_factory, storage, monkeypatch, mutation
):
    """Exercise real input writers in the former check-to-commit race window."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import text

    from qurylys.documents.review import add_review
    from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner
    from qurylys.jobs.service import Outcome, run_job

    doc_id, _ = process_boq(
        client, project_id, session_factory, storage, "contract_ru", doc_type="contract"
    )
    receipt = client.post(f"/api/v1/documents/{doc_id}/reprocess")
    assert receipt.status_code == 202
    job_id = uuid.UUID(receipt.json()["id"])
    original_persist = service._persist
    futures = []

    def write():
        if mutation == "run":
            return run_job(
                job_id,
                session_factory=session_factory,
                storage=storage,
                runner=PymupdfPipelineRunner(),
            )
        with session_factory() as writer:
            current = service.current_run_id(writer, uuid.UUID(doc_id))
            field = writer.scalar(
                select(ExtractedField).where(ExtractedField.extraction_run_id == current)
            )
            return add_review(
                writer,
                field,
                uuid.UUID(doc_id),
                action="reject",
                value=None,
                reason_code=None,
                comment=None,
                reviewer="synthetic reviewer",
                expected_seq=0,
            )

    def persist_with_concurrent_writer(session, *args, **kwargs):
        validator_pid = session.scalar(text("SELECT pg_backend_pid()"))
        futures.append(pool.submit(write))
        deadline = time.monotonic() + 10
        # Observe the actual PostgreSQL lock wait, not an assumed scheduling delay.
        with session_factory() as observer:
            while time.monotonic() < deadline:
                blocked = observer.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                        "WHERE :pid = ANY(pg_blocking_pids(pid)))"
                    ),
                    {"pid": validator_pid},
                )
                if blocked:
                    break
                assert not futures[0].done(), "writer crossed the final snapshot before commit"
                time.sleep(0.01)
            else:
                pytest.fail("input writer did not wait on validation publication")
        result = original_persist(session, *args, **kwargs)
        assert not futures[0].done()
        return result

    monkeypatch.setattr(service, "_persist", persist_with_concurrent_writer)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with session_factory() as session:
            run = service.run_validation(session, uuid.UUID(project_id))
            assert run.status == "completed", run.error
            manifest = run.counts["input_manifest"]
        outcome = futures[0].result(timeout=10)
        if mutation == "run":
            assert outcome is Outcome.COMPLETED
    with session_factory() as session:
        changed = service._input_manifest(service._load_batch(session, uuid.UUID(project_id)))
        assert changed != manifest
        # The historical identity remains truthful after a later committed mutation.
        assert session.get(type(run), run.id).counts["input_manifest"] == manifest
