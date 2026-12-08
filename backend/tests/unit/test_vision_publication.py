"""Synthetic current-state admission; PostgreSQL blocking is a separate integration gate."""

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
import test_vision_reference as references
from sqlalchemy.dialects import postgresql

from qurylys.db.models import Document, ExtractedField, ExtractionRun, Project
from qurylys.extraction.vision.stage import VisionValidation
from qurylys.jobs import vision_publication as publication


@pytest.fixture
def admission(tmp_path, request):
    attempt = references.artifacts.attempt.__wrapped__(tmp_path)
    storage, kw = attempt
    if getattr(request, "param", None) == "owned":
        from dataclasses import replace

        from qurylys.extraction.vision.source import prepare_vision_source

        kw["source"] = replace(kw["source"], owner_job_id=uuid4(), owner_attempt_id=uuid4())
        kw["prepared"] = prepare_vision_source(
            tmp_path / "synthetic.pdf", kw["source"], kw["current"], [(1, None)]
        )
    sf, session, artifact, _, ledger = references.setup_reference(attempt)
    references.register(attempt, sf, artifact)
    reference = session.add.call_args.args[0]
    from qurylys.db.models import VisionArtifactReference

    session.get.side_effect = lambda model, _: (
        reference if model is VisionArtifactReference else ledger
    )
    content = (tmp_path / "synthetic.pdf").read_bytes()
    staged = storage.stage([content], max_bytes=len(content))
    storage.promote(staged, "originals", "synthetic/original.pdf")
    source = kw["source"]
    project = Project(id=source.project_id, name="Synthetic", archived_at=None)
    doc = Document(
        id=source.document_id,
        project_id=source.project_id,
        sha256=source.original_sha256,
        storage_key="synthetic/original.pdf",
        size_bytes=len(content),
        doc_type="contract",
        status="PROCESSED",
    )
    run = ExtractionRun(id=source.generation_id, document_id=doc.id, status="completed")
    row = ExtractedField(
        id=uuid4(),
        extraction_run_id=run.id,
        field_name="contract_number",
        value_type="string",
        method="rule",
        evidence_status="not_applicable",
        flags=[],
    )
    session.scalar.side_effect = [project, doc, run, run.id, None, None]
    session.scalars.return_value = [row]
    session.connection.return_value.dialect.name = "postgresql"
    session.connection.return_value.get_isolation_level.return_value = "READ COMMITTED"
    return attempt, sf, session, reference, project, doc, run, row


def guard(admission):
    attempt, sf, *_ = admission
    return publication.guard_current_vision_attempt(
        sf, attempt[0], attempt[1]["attempt_id"], **references.ledgers.read_kw(attempt[1])
    )


@pytest.mark.parametrize(
    "case,allowed",
    [
        ("published", True),
        ("no_job", False),
        ("null_pointer", False),
        ("other_document", False),
        ("detached_newest_run", False),
        ("newer_null_job", True),
        ("newer_published_job", False),
        ("same_timestamp_larger_id", False),
    ],
)
def test_admission_requires_analyzer_published_generation(admission, case, allowed, monkeypatch):
    """Run the actual pointer SELECT on SQLite; other admission state stays synthetic.

    No PostgreSQL locks/durability are claimed by this test. Minimal DDL avoids
    replacing PostgreSQL-only business constraints with SQLite approximations.
    """
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from qurylys.db.models import ProcessingJob

    attempt, _, session, _, _, doc, run, _ = admission
    original_scalar = iter([*admission[4:7], None, None])

    def select_state(statement):
        if statement.column_descriptions[0]["expr"] is ProcessingJob.current_run_id:
            return db.scalar(statement)
        return next(original_scalar)

    engine = create_engine("sqlite://")
    with Session(engine) as db:
        db.execute(
            text(
                "CREATE TABLE processing_job (id CHAR(32) PRIMARY KEY, document_id CHAR(32), "
                "current_run_id CHAR(32), created_at DATETIME)"
            )
        )
        job_id = "1" * 32
        if case != "no_job":
            db.execute(
                text("INSERT INTO processing_job VALUES (:id, :doc, :run, :at)"),
                {
                    "id": job_id,
                    "doc": (uuid4() if case == "other_document" else doc.id).hex,
                    "run": None
                    if case == "null_pointer"
                    else (uuid4() if case == "detached_newest_run" else run.id).hex,
                    "at": "2026-11-13 10:00:00",
                },
            )
        if case in ("newer_null_job", "newer_published_job", "same_timestamp_larger_id"):
            db.execute(
                text("INSERT INTO processing_job VALUES (:id, :doc, :run, :at)"),
                {
                    "id": "2" * 32,
                    "doc": doc.id.hex,
                    "run": None if case == "newer_null_job" else uuid4().hex,
                    "at": "2026-11-13 10:00:00"
                    if case == "same_timestamp_larger_id"
                    else "2026-11-13 11:00:00",
                },
            )
        session.scalar.side_effect = select_state
        if allowed:
            with guard(admission) as (_, result):
                assert result.fields[0].model_value == "Q-105"
        else:
            opened = MagicMock(side_effect=AssertionError("must refuse before storage I/O"))
            monkeypatch.setattr(attempt[0], "open", opened)
            with pytest.raises(ValueError, match="published generation"), guard(admission):
                pytest.fail("unpublished generation escaped")
            opened.assert_not_called()
    engine.dispose()


def test_registered_result_is_read_under_shared_lock_until_body_finishes(admission):
    attempt, sf, session, *_ = admission
    session.reset_mock(side_effect=False, return_value=False)
    context = sf.begin.return_value
    context.__exit__.reset_mock()
    with guard(admission) as (owned, result):
        assert owned is session
        assert result.fields[0].model_value == "Q-105"
        assert result.fields[0].requires_review
        assert result.fields[0].evidence.page_no == 1
        context.__exit__.assert_not_called()
        assert "pg_advisory_xact_lock" in str(session.execute.call_args.args[0])
        assert session.execute.call_args.args[1] == {
            "k": f"validation-inputs:{attempt[1]['source'].project_id}"
        }
        session.add.assert_not_called()  # admission alone writes no prediction/review
        session.commit.assert_not_called()
    context.__exit__.assert_called_once_with(None, None, None)
    statements = [call.args[0] for call in session.scalar.call_args_list]
    for statement, lock_sql in zip(
        statements[:2], ["FOR NO KEY UPDATE", "FOR UPDATE"], strict=True
    ):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        assert lock_sql in sql
        assert statement.get_execution_options()["populate_existing"]
    sql = str(statements[2].compile(dialect=postgresql.dialect()))
    assert "created_at DESC, extraction_run.id DESC" in sql


@pytest.mark.parametrize(
    "change",
    [
        "project_missing",
        "archived",
        "document_missing",
        "project_id",
        "sha256",
        "doc_type",
        "status",
        "run_missing",
        "run_id",
        "run_status",
        "active",
        "reviewed",
        "field_missing",
        "extra_field",
        "field_name",
        "value_type",
        "raw_value",
        "normalized_value",
        "normalized_decimal",
        "normalized_date",
        "method",
        "rule_id",
        "flags",
        "evidence_status",
    ],
)
def test_changed_database_inputs_refuse_before_original_or_artifact_io(
    admission, change, monkeypatch
):
    attempt, _, session, _, project, doc, run, row = admission
    scalar = [project, doc, run, run.id, None, None]
    if change == "project_missing":
        scalar[0] = None
    elif change == "archived":
        project.archived_at = datetime.now(UTC)
    elif change == "document_missing":
        scalar[1] = None
    elif change in ("project_id", "sha256", "doc_type", "status"):
        setattr(
            doc,
            change,
            {
                "project_id": uuid4(),
                "sha256": "0" * 64,
                "doc_type": "boq",
                "status": "PROCESSING_FAILED",
            }[change],
        )
    elif change.startswith("run_"):
        if change == "run_missing":
            scalar[2] = None
        else:
            setattr(run, change[4:], uuid4() if change == "run_id" else "failed")
    elif change in ("active", "reviewed"):
        scalar[4 if change == "active" else 5] = uuid4()
    elif change == "field_missing":
        session.scalars.return_value = []
    elif change == "extra_field":
        session.scalars.return_value = [row, row]
    else:
        setattr(
            row,
            change,
            {
                "flags": ["changed"],
                "method": "llm",
                "field_name": "currency",
                "evidence_status": "unlocated",
            }.get(change, "changed"),
        )
    session.scalar.side_effect = scalar
    opened = MagicMock(side_effect=AssertionError("must refuse before storage I/O"))
    monkeypatch.setattr(attempt[0], "open", opened)
    with pytest.raises(ValueError, match="vision"), guard(admission):
        pytest.fail("stale result escaped")
    opened.assert_not_called()


@pytest.mark.parametrize("change", ["size", "key", "bytes", "oversize"])
def test_original_missing_or_changed_refuses_before_artifact_read(admission, change, monkeypatch):
    from io import BytesIO

    attempt, _, _, _, _, doc, *_ = admission
    read = MagicMock(side_effect=AssertionError("artifact must not be read"))
    monkeypatch.setattr(publication, "read_registered_vision_attempt", read)
    if change == "size":
        doc.size_bytes += 1
    elif change == "key":
        doc.storage_key = "missing/original.pdf"
    else:
        monkeypatch.setattr(
            attempt[0],
            "open",
            lambda *_: BytesIO(
                b"bad" if change == "bytes" else b"x" * (publication.MAX_SOURCE_BYTES + 1)
            ),
        )
    with pytest.raises((ValueError, FileNotFoundError)), guard(admission):
        pytest.fail("bad original escaped")
    read.assert_not_called()


def test_database_reference_hash_still_checked_after_current_state(admission):
    admission[3].sha256 = "0" * 64
    with pytest.raises(ValueError), guard(admission):
        pytest.fail("forged artifact escaped")


def test_changed_prepared_input_still_refused(admission):
    admission[0][1]["prepared"].pages[0]._segs.clear()
    with pytest.raises(ValueError), guard(admission):
        pytest.fail("stale geometry escaped")


@pytest.mark.parametrize("phase", ["body", "commit"])
def test_body_or_uncertain_commit_failure_is_not_swallowed(admission, phase):
    _, sf, session, *_ = admission
    before = sf.begin.call_count
    if phase == "commit":
        sf.begin.return_value.__exit__.side_effect = OSError("uncertain COMMIT")
    with pytest.raises(OSError), guard(admission):
        if phase == "body":
            raise OSError("synthetic publisher refusal")
    session.commit.assert_not_called()
    assert sf.begin.call_count == before + 1  # no replay


def test_error_validation_never_reaches_caller(admission, monkeypatch):
    monkeypatch.setattr(
        publication,
        "read_registered_vision_attempt",
        lambda *_, **__: VisionValidation(error="stale_source_binding"),
    )
    with pytest.raises(ValueError, match="validation refused"), guard(admission):
        pytest.fail("invalid result escaped")


def test_duplicate_current_fields_cannot_collapse_into_one(admission):
    admission[0][1]["current"] *= 2
    with pytest.raises(ValueError, match="current fields mismatch"), guard(admission):
        pytest.fail("duplicate snapshot escaped")


@pytest.mark.parametrize("isolation", ["REPEATABLE READ", "SERIALIZABLE", "AUTOCOMMIT"])
def test_incompatible_snapshot_isolation_refused_before_lock(admission, isolation):
    session = admission[2]
    session.connection.return_value.get_isolation_level.return_value = isolation
    session.execute.reset_mock()
    with pytest.raises(ValueError, match="READ COMMITTED"), guard(admission):
        pytest.fail("stale isolation admitted")
    session.execute.assert_not_called()


@pytest.mark.parametrize(
    "vtype,normalized,stored",
    [
        ("string", "SYN-123", "SYN-123"),
        ("currency", "KZT", "KZT"),
        (
            "party",
            {"legal_form": "TOO", "name": "Synthetic"},
            '{"name":"Synthetic", "legal_form":"TOO"}',
        ),
        ("deadline", {"kind": "duration", "days": 30}, '{"days":30,"kind":"duration"}'),
        ("decimal", "123.4567", "123.4567"),
        ("date", "2026-11-13", "2026-11-13"),
    ],
)
def test_found_prediction_inputs_match_without_reformatting_digits(vtype, normalized, stored):
    from datetime import date
    from decimal import Decimal

    from qurylys.extraction.models import ExtractedField as Snapshot

    snapshot = Snapshot(
        field_name="synthetic",
        value_type=vtype,
        status="found",
        raw_value="Synthetic",
        normalized_value=normalized,
        method="ocr",
        flags=("needs_review",),
        rule_id="synthetic-v1",
    )
    row = ExtractedField(
        value_type=vtype,
        raw_value="Synthetic",
        normalized_value=stored,
        method="ocr",
        flags=["needs_review"],
        rule_id="synthetic-v1",
        evidence_status="unlocated",
        normalized_decimal=Decimal(stored) if vtype == "decimal" else None,
        normalized_date=date.fromisoformat(stored) if vtype == "date" else None,
    )
    assert publication._matches(row, snapshot)
    row.normalized_value = "changed"
    assert not publication._matches(row, snapshot)


@pytest.mark.parametrize("vtype,value", [("party", "not json"), ("deadline", "[wrong")])
def test_malformed_persisted_structure_is_refused(vtype, value):
    from qurylys.extraction.models import ExtractedField as Snapshot

    row = ExtractedField(value_type=vtype, normalized_value=value)
    snapshot = Snapshot.not_found("synthetic", vtype)
    assert not publication._matches(row, snapshot)


def test_missing_field_with_unexpected_evidence_refuses_before_storage(admission, monkeypatch):
    from qurylys.db.models import FieldEvidence

    attempt, _, _, _, _, _, _, row = admission
    row.evidence = [FieldEvidence(text_span="unexpected independent evidence")]
    opened = MagicMock(side_effect=AssertionError("must refuse before storage I/O"))
    monkeypatch.setattr(attempt[0], "open", opened)
    with pytest.raises(ValueError, match="current fields mismatch"), guard(admission):
        pytest.fail("changed evidence escaped")
    opened.assert_not_called()


@pytest.fixture
def located_prediction():
    from decimal import Decimal

    from qurylys.db.models import DocumentPage, FieldEvidence
    from qurylys.extraction.models import Evidence
    from qurylys.extraction.models import ExtractedField as Snapshot

    document_id = uuid4()
    snapshot = Snapshot(
        field_name="contract_number",
        value_type="string",
        status="found",
        raw_value="Q-105",
        normalized_value="Q-105",
        evidence=Evidence(
            page_no=2,
            bbox=(10.125, 20.124, 80.005, 40.001),
            page_width=595.275,
            page_height=841.884,
            text_span="Q-105",
            char_start=9,
            char_end=14,
        ),
    )
    page = DocumentPage(
        id=uuid4(),
        document_id=document_id,
        page_no=2,
        width=Decimal("595.28"),
        height=Decimal("841.88"),
    )
    evidence = FieldEvidence(
        page=page,
        source="text_layer",
        text_span="Q-105",
        char_start=9,
        char_end=14,
        bbox=[Decimal(s) for s in ("10.13", "20.12", "80.01", "40.00")],
    )
    row = ExtractedField(
        value_type="string",
        method="rule",
        raw_value="Q-105",
        normalized_value="Q-105",
        evidence_status="located",
        flags=[],
        evidence=[evidence],
    )
    return row, snapshot, document_id


def test_located_prediction_matches_postgresql_numeric_precision(located_prediction):
    row, snapshot, document_id = located_prediction
    assert publication._matches(row, snapshot, document_id=document_id)
    assert snapshot.evidence.bbox[0] == 10.125  # no source geometry rewrite


@pytest.mark.parametrize(
    "change",
    [
        "document",
        "page_no",
        "width",
        "height",
        "missing_page",
        "bbox",
        "short_bbox",
        "missing_bbox",
        "text_span",
        "char_start",
        "char_end",
        "source",
        "missing_evidence",
        "extra_evidence",
        "unlocated",
        "not_applicable",
        "missing_snapshot_evidence",
    ],
)
def test_changed_located_evidence_refuses(located_prediction, change):
    from decimal import Decimal

    row, snapshot, document_id = located_prediction
    evidence = row.evidence[0]
    if change == "document":
        evidence.page.document_id = uuid4()
    elif change == "page_no":
        evidence.page.page_no += 1
    elif change in ("width", "height"):
        setattr(evidence.page, change, getattr(evidence.page, change) + Decimal("0.01"))
    elif change == "missing_page":
        evidence.page = None
    elif change == "bbox":
        evidence.bbox = [*evidence.bbox[:3], Decimal("40.01")]
    elif change == "short_bbox":
        evidence.bbox = evidence.bbox[:3]
    elif change == "missing_bbox":
        evidence.bbox = None
    elif change in ("text_span", "char_start", "char_end", "source"):
        setattr(evidence, change, "changed" if change in ("text_span", "source") else 100)
    elif change == "missing_evidence":
        row.evidence = []
    elif change == "extra_evidence":
        row.evidence = [evidence, evidence]
    elif change in ("unlocated", "not_applicable"):
        row.evidence_status = change
    else:
        snapshot = snapshot.model_copy(update={"evidence": None})
    assert not publication._matches(row, snapshot, document_id=document_id)


@pytest.mark.parametrize("status", ["located", "not_applicable"])
def test_found_unlocated_prediction_requires_exact_evidence_status(status):
    from qurylys.extraction.models import ExtractedField as Snapshot

    snapshot = Snapshot(
        field_name="contract_number",
        value_type="string",
        status="found",
        raw_value="Q-105",
        normalized_value="Q-105",
    )
    row = ExtractedField(
        value_type="string",
        method="rule",
        raw_value="Q-105",
        normalized_value="Q-105",
        evidence_status=status,
        flags=[],
    )
    assert not publication._matches(row, snapshot)


@pytest.mark.parametrize("method", ["llm", "vlm"])
@pytest.mark.parametrize("change", [None, "method", "value", "reviewed"])
def test_post_llm_current_fields_survive_full_artifact_admission(
    admission, tmp_path, method, change
):
    from qurylys.db.models import VisionArtifactReference
    from qurylys.extraction.vision.source import prepare_vision_source

    attempt, _, _, _, project, doc, run, missing_row = admission
    row = ExtractedField(
        extraction_run_id=run.id,
        field_name="currency",
        value_type="currency",
        method=method,
        raw_value="KZT",
        normalized_value="KZT",
        evidence_status="unlocated",
        rule_id="synthetic-prior-model-v1",
        flags=["needs_review"],
    )
    missing_row.extraction_run_id = run.id
    kw = attempt[1]
    kw["current"] = list(
        publication.snapshot_vision_fields(
            [missing_row, row], document_id=doc.id, generation_id=run.id
        )
    )
    kw["prepared"] = prepare_vision_source(
        tmp_path / "synthetic.pdf", kw["source"], kw["current"], [(1, None)]
    )
    kw["attempt_id"] = uuid4()
    assert kw["prepared"].request.json_schema["required"] == ["contract_number"]
    sf, session, artifact, _, ledger = references.setup_reference(attempt)
    references.register(attempt, sf, artifact)
    reference = session.add.call_args.args[0]
    session.get.side_effect = lambda model, _: (
        reference if model is VisionArtifactReference else ledger
    )
    session.connection.return_value.dialect.name = "postgresql"
    session.connection.return_value.get_isolation_level.return_value = "READ COMMITTED"
    session.scalar.side_effect = [
        project,
        doc,
        run,
        run.id,
        None,
        uuid4() if change == "reviewed" else None,
    ]
    session.scalars.return_value = [missing_row, row]
    if change == "method":
        row.method = "rule"
    elif change == "value":
        row.raw_value = row.normalized_value = "USD"
    session.add.reset_mock()
    revised = (attempt, sf, session, reference, project, doc, run, missing_row)
    if change is None:
        with guard(revised) as (_, result):
            assert [f.field_name for f in result.fields] == ["contract_number"]
            assert result.fields[0].model_value == "Q-105"
        assert row.method == method and row.normalized_value == "KZT"
        session.add.assert_not_called()
    else:
        with (
            pytest.raises(ValueError, match=r"current fields mismatch|reviewed fields"),
            guard(revised),
        ):
            pytest.fail("changed model prediction or review escaped admission")
