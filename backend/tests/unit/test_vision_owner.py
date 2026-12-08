"""Bound owning-job fences, real artifact joins; no models or PostgreSQL runtime."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
import test_vision_publication as admission_tests
from sqlalchemy.dialects import postgresql

from qurylys.db.models import JobAttempt, ProcessingJob
from qurylys.extraction.vision.source import validate_prepared_vision

guard = admission_tests.guard


@pytest.fixture
def admission(tmp_path, request):
    return admission_tests.admission.__wrapped__(tmp_path, request)


@pytest.fixture
def owner(admission):
    source = admission[0][1]["source"]
    job = ProcessingJob(
        id=source.owner_job_id,
        document_id=source.document_id,
        scope="document",
        kind="reprocess",
        status="PROCESSING",
        cancel_requested=False,
        current_run_id=None,
    )
    attempt = JobAttempt(
        id=source.owner_attempt_id,
        job_id=job.id,
        attempt_no=2,
        status="running",
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    session = admission[2]
    session.scalar.side_effect = [job, attempt, *admission[4:7], source.generation_id, None, None]
    return job, attempt


@pytest.mark.parametrize("admission", ["owned"], indirect=True)
def test_owner_is_bound_through_artifact_ledger_and_held_until_commit(admission, owner):
    session = admission[2]
    session.commit.reset_mock()
    session.add.reset_mock()
    with guard(admission) as (_, result):
        assert result.fields[0].model_value == "Q-105"
        session.commit.assert_not_called()
        session.add.assert_not_called()
    statements = [c.args[0] for c in session.scalar.call_args_list]
    for stmt in statements[:2]:
        assert "FOR UPDATE" in str(stmt.compile(dialect=postgresql.dialect()))
        assert stmt.get_execution_options()["populate_existing"]
    attempt_sql = str(statements[1].compile(dialect=postgresql.dialect()))
    assert "attempt_no DESC" in attempt_sql
    active = statements[-2].compile(dialect=postgresql.dialect())
    assert "processing_job.id !=" in str(active)
    assert owner[0].id in active.params.values()


@pytest.mark.parametrize("admission", ["owned"], indirect=True)
@pytest.mark.parametrize(
    "change",
    [
        "job_missing",
        "document",
        "scope",
        "kind",
        "status",
        "cancel",
        "published",
        "attempt_missing",
        "superseded",
        "attempt_job",
        "attempt_status",
        "expired",
        "no_lease",
        "naive_lease",
        "other_active",
    ],
)
def test_invalid_owner_refuses_before_original_or_artifact_io(
    admission, owner, change, monkeypatch
):
    job, attempt = owner
    if change == "document":
        job.document_id = uuid4()
    elif change == "scope":
        job.scope = "project"
    elif change == "kind":
        job.kind = "index"
    elif change == "status":
        job.status = "CANCELLED"
    elif change == "cancel":
        job.cancel_requested = True
    elif change == "published":
        job.current_run_id = uuid4()
    elif change == "superseded":
        attempt.id = uuid4()
    elif change == "attempt_job":
        attempt.job_id = uuid4()
    elif change == "attempt_status":
        attempt.status = "failed"
    elif change == "expired":
        attempt.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    elif change == "no_lease":
        attempt.lease_expires_at = None
    elif change == "naive_lease":
        attempt.lease_expires_at = datetime.now()
    admission[2].scalar.side_effect = [
        None if change == "job_missing" else job,
        None if change == "attempt_missing" else attempt,
        *admission[4:7],
        admission[6].id,
        uuid4() if change == "other_active" else None,
        None,
    ]
    opened = MagicMock(side_effect=AssertionError("must refuse before I/O"))
    monkeypatch.setattr(admission[0][0], "open", opened)
    message = "processing still active" if change == "other_active" else "owning"
    with pytest.raises(ValueError, match=message), guard(admission):
        pytest.fail("invalid worker escaped")
    opened.assert_not_called()


@pytest.mark.parametrize("admission", ["owned"], indirect=True)
@pytest.mark.parametrize("key", ["owner_job_id", "owner_attempt_id"])
def test_owner_substitution_invalidates_input_binding(admission, owner, key):
    kw = admission[0][1]
    changed = replace(kw["source"], **{key: uuid4()})
    assert validate_prepared_vision(kw["prepared"], changed, kw["current"], None).error == (
        "stale_source_binding"
    )
    with pytest.raises(ValueError, match="owning job identity"):
        replace(kw["source"], **{key: None})
    with pytest.raises(ValueError, match="owning job identity"):
        replace(kw["source"], **{key: "synthetic-private-invalid-identity"})


@pytest.mark.parametrize("admission", ["owned"], indirect=True)
def test_previous_source_protocol_is_refused_without_replay(admission, owner):
    kw = admission[0][1]
    previous = replace(kw["prepared"], source_version="vision-source-1.0.0")
    assert validate_prepared_vision(previous, kw["source"], kw["current"], None).error == (
        "stale_source_binding"
    )


@pytest.mark.parametrize("admission", ["owned"], indirect=True)
@pytest.mark.parametrize("other", [None, "other_document", "COMPLETED", "PENDING", "PROCESSING"])
def test_actual_active_query_excludes_only_bound_job(admission, owner, other):
    """Execute the guard's actual active-job SELECT; SQLite proves selection, not locks."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    job, attempt = owner
    state = iter([job, attempt, *admission[4:7], admission[6].id, None])
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        db.execute(
            text("CREATE TABLE processing_job (id CHAR(32), document_id CHAR(32), status TEXT)")
        )
        db.execute(
            text("INSERT INTO processing_job VALUES (:id, :doc, 'PROCESSING')"),
            {"id": job.id.hex, "doc": job.document_id.hex},
        )
        if other is not None:
            db.execute(
                text("INSERT INTO processing_job VALUES (:id, :doc, :status)"),
                {
                    "id": uuid4().hex,
                    "doc": (uuid4() if other == "other_document" else job.document_id).hex,
                    "status": "PROCESSING" if other == "other_document" else other,
                },
            )

        def scalar(statement):
            if statement.column_descriptions[0]["expr"] is ProcessingJob.id:
                return db.scalar(statement)
            return next(state)

        admission[2].scalar.side_effect = scalar
        if other in ("PENDING", "PROCESSING"):
            with pytest.raises(ValueError, match="processing still active"), guard(admission):
                pytest.fail("unrelated active job escaped")
        else:
            with guard(admission) as (_, result):
                assert result.fields[0].requires_review
    engine.dispose()
