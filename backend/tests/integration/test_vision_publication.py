"""PostgreSQL admission/lock proof; synthetic originals, no model or product publication."""

import hashlib
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import UUID, uuid4

import pytest
from conftest import make_pdf
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from qurylys.db.models import (
    Document,
    ExtractedField,
    ExtractionRun,
    JobAttempt,
    ProcessingJob,
    ValidationRun,
)
from qurylys.db.project_inputs import lock_project_inputs
from qurylys.extraction.models import ExtractedField as Snapshot
from qurylys.extraction.vision.source import VisionSource, prepare_vision_source
from qurylys.inference.base import CallPurpose, LedgerEntry, LlmResponse, ModelConfig
from qurylys.jobs import vision_publication
from qurylys.jobs.vision_acceptance import accept_vision_candidates, read_vision_acceptance
from qurylys.jobs.vision_artifacts import persist_vision_attempt
from qurylys.jobs.vision_ledger import VisionAttemptLedger
from qurylys.jobs.vision_reference import register_vision_artifact

pytestmark = pytest.mark.integration


@pytest.fixture
def registered_admission(session_factory, project_id, storage, tmp_path, request):
    content = make_pdf("Contract Q-105")
    digest = hashlib.sha256(content).hexdigest()
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(content)
    doc_id, run_id, attempt_id = uuid4(), uuid4(), uuid4()
    owned = getattr(request, "param", None) == "owned"
    source = VisionSource(
        UUID(project_id),
        doc_id,
        run_id,
        digest,
        uuid4() if owned else None,
        uuid4() if owned else None,
    )
    current = [Snapshot.not_found("contract_number", "string")]
    prepared = prepare_vision_source(path, source, current, [(1, None)])
    config = ModelConfig(provider="ollama", model_id="synthetic-only", model_version="test-v1")
    staged = storage.stage([content], max_bytes=len(content))
    storage.promote(staged, "originals", "synthetic/original.pdf")
    with session_factory.begin() as db:
        db.add(
            Document(
                id=doc_id,
                project_id=UUID(project_id),
                filename_original="synthetic.pdf",
                storage_key="synthetic/original.pdf",
                size_bytes=len(content),
                sha256=digest,
                doc_type="contract",
                status="PROCESSED",
            )
        )
        db.flush()
        db.add(
            ExtractionRun(
                id=run_id,
                document_id=doc_id,
                pipeline_version="synthetic",
                methods=["rule"],
                status="completed",
            )
        )
        db.flush()
        db.add(
            ProcessingJob(
                document_id=doc_id,
                status="COMPLETED",
                current_run_id=run_id,
            )
        )
        db.add(
            ExtractedField(
                extraction_run_id=run_id,
                field_name="contract_number",
                value_type="string",
                method="rule",
                evidence_status="not_applicable",
            )
        )
        if owned:
            db.add(
                ProcessingJob(
                    id=source.owner_job_id,
                    document_id=doc_id,
                    kind="reprocess",
                    status="PROCESSING",
                    methods=["rule"],
                )
            )
            db.flush()
            db.add(
                JobAttempt(
                    id=source.owner_attempt_id,
                    job_id=source.owner_job_id,
                    attempt_no=1,
                    status="running",
                    lease_expires_at=datetime.now(UTC) + timedelta(minutes=10),
                )
            )
    kw = dict(prepared=prepared, source=source, current=current, config=config)
    ledger = VisionAttemptLedger(session_factory, attempt_id=attempt_id, **kw)
    ledger.claim_invocation()
    ledger.record(
        LedgerEntry(
            purpose=CallPurpose.EXTRACTION,
            config=config,
            is_hosted=False,
            project_id=project_id,
            outcome="ok",
        )
    )
    artifact = persist_vision_attempt(
        storage,
        attempt_id=attempt_id,
        **kw,
        response=LlmResponse(raw_text='{"contract_number":"Q-105"}', latency_ms=0),
    )
    register_vision_artifact(session_factory, storage, artifact, **kw)
    return attempt_id, kw


def test_guard_does_not_deadlock_validator_fk_and_retains_input_lock(
    session_factory, project_id, storage, registered_admission, monkeypatch
):
    attempt_id, kw = registered_admission
    fk_held, enter_guard, trying_inputs = Event(), Event(), Event()

    def validator():
        with session_factory.begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '3s'"))
            # Matches run_validation: real INSERT/FK lock before the input guard.
            db.add(
                ValidationRun(
                    project_id=UUID(project_id),
                    status="running",
                    rules_version="synthetic",
                    config={},
                )
            )
            db.flush()
            fk_held.set()
            assert enter_guard.wait(5)
            trying_inputs.set()
            lock_project_inputs(db, UUID(project_id))

    def bounded_lock(db, project):
        db.execute(text("SET LOCAL lock_timeout = '1s'"))
        lock_project_inputs(db, project)

    monkeypatch.setattr(vision_publication, "lock_project_inputs", bounded_lock)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(validator)
        try:
            assert fk_held.wait(5)
            with vision_publication.guard_current_vision_attempt(
                session_factory, storage, attempt_id, **kw
            ) as (_, result):
                assert result.fields[0].model_value == "Q-105"
                enter_guard.set()
                assert trying_inputs.wait(5)
                with pytest.raises(TimeoutError):
                    future.result(timeout=0.1)
            future.result(timeout=5)
        finally:
            enter_guard.set()


def test_acceptance_is_immutable_historical_metadata(
    session_factory, storage, registered_admission
):
    attempt_id, kw = registered_admission
    source = kw["source"]
    receipt = accept_vision_candidates(session_factory, storage, attempt_id, **kw)
    assert receipt.field_names == ("contract_number",)
    assert receipt.generation_id == source.generation_id
    assert (
        read_vision_acceptance(
            session_factory,
            attempt_id,
            project_id=source.project_id,
            document_id=source.document_id,
        )
        == receipt
    )
    with pytest.raises(ValueError, match="already exists"):
        accept_vision_candidates(session_factory, storage, attempt_id, **kw)
    for sql in (
        "UPDATE vision_candidate_acceptance SET validation_version = 'changed'",
        "DELETE FROM vision_candidate_acceptance",
        "TRUNCATE vision_candidate_acceptance",
    ):
        with pytest.raises(DBAPIError, match="append-only"), session_factory.begin() as db:
            db.execute(text(sql))
    # Admission has not appended a detached run or changed the existing prediction.
    with session_factory() as db:
        assert db.scalar(text("SELECT count(*) FROM extraction_run")) == 1
        assert db.scalar(text("SELECT count(*) FROM extracted_field")) == 1
        assert db.scalar(text("SELECT raw_value FROM extracted_field")) is None


@pytest.mark.parametrize("pointer", ["missing_job", "null", "different_run"])
def test_latest_unpublished_generation_cannot_create_receipt(
    session_factory, storage, registered_admission, pointer
):
    attempt_id, kw = registered_admission
    source = kw["source"]
    with session_factory.begin() as db:
        if pointer == "missing_job":
            db.execute(
                text("DELETE FROM processing_job WHERE document_id = :doc"),
                {
                    "doc": source.document_id,
                },
            )
        else:
            other_run = uuid4()
            if pointer == "different_run":
                db.add(
                    ExtractionRun(
                        id=other_run,
                        document_id=source.document_id,
                        pipeline_version="synthetic",
                        methods=["rule"],
                        status="completed",
                        # Keep the prepared source as newest ExtractionRun, while
                        # the job publishes a different generation.
                        created_at=datetime(2020, 1, 1, tzinfo=UTC),
                    )
                )
                db.flush()
            db.execute(
                text("UPDATE processing_job SET current_run_id = :run WHERE document_id = :doc"),
                {
                    "run": other_run if pointer == "different_run" else None,
                    "doc": source.document_id,
                },
            )
    with pytest.raises(ValueError, match="published generation"):
        accept_vision_candidates(session_factory, storage, attempt_id, **kw)
    with session_factory() as db:
        assert db.scalar(text("SELECT count(*) FROM vision_candidate_acceptance")) == 0


@pytest.mark.parametrize("registered_admission", ["owned"], indirect=True)
def test_owner_lock_serializes_cancellation_and_refuses_next_admission(
    session_factory,
    storage,
    registered_admission,
):
    attempt_id, kw = registered_admission
    source = kw["source"]
    trying_cancel = Event()

    def cancel():
        with session_factory.begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '3s'"))
            trying_cancel.set()
            # The API's cancellation UPDATE takes this same job row lock.
            job = db.get_one(ProcessingJob, source.owner_job_id, with_for_update=True)
            job.cancel_requested = True

    with ThreadPoolExecutor(max_workers=1) as pool:
        with vision_publication.guard_current_vision_attempt(
            session_factory, storage, attempt_id, **kw
        ) as (_, result):
            assert result.fields[0].requires_review
            future = pool.submit(cancel)
            assert trying_cancel.wait(5)
            with pytest.raises(TimeoutError):
                future.result(timeout=0.1)
        future.result(timeout=5)
    with (
        pytest.raises(ValueError, match="owning job"),
        vision_publication.guard_current_vision_attempt(session_factory, storage, attempt_id, **kw),
    ):
        pytest.fail("cancelled owner escaped admission")


@pytest.mark.parametrize("registered_admission", ["owned"], indirect=True)
def test_reclaimed_owner_cannot_consume_registered_candidates(
    session_factory,
    storage,
    registered_admission,
):
    attempt_id, kw = registered_admission
    source = kw["source"]
    with session_factory.begin() as db:
        old = db.get_one(JobAttempt, source.owner_attempt_id)
        old.status = "failed"
        db.add(
            JobAttempt(
                job_id=source.owner_job_id,
                attempt_no=2,
                status="running",
                lease_expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
        )
    with (
        pytest.raises(ValueError, match="owning attempt"),
        vision_publication.guard_current_vision_attempt(session_factory, storage, attempt_id, **kw),
    ):
        pytest.fail("reclaimed worker escaped admission")
