"""Execute consumer generation selection on SQLite; no PostgreSQL locking proof."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from qurylys.annotation.forms import latest_run
from qurylys.db.models import Document
from qurylys.retrieval.indexing import _latest_run_subquery, latest_run_id
from qurylys.validation.service import current_run_id


@pytest.fixture
def generations():
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        db.execute(text("CREATE TABLE document (id CHAR(32) PRIMARY KEY)"))
        db.execute(
            text(
                "CREATE TABLE processing_job (id CHAR(32) PRIMARY KEY, document_id CHAR(32), "
                "current_run_id CHAR(32), created_at DATETIME)"
            )
        )
        db.execute(
            text(
                "CREATE TABLE extraction_run (id CHAR(32) PRIMARY KEY, document_id CHAR(32), "
                "job_attempt_id CHAR(32), pipeline_version TEXT, methods TEXT, provider TEXT, "
                "model_id TEXT, model_version TEXT, prompt_version TEXT, params TEXT, "
                "raw_output TEXT, status TEXT, created_at DATETIME)"
            )
        )
        doc, other, published, detached = (uuid4() for _ in range(4))
        for identity in (doc, other):
            db.execute(text("INSERT INTO document VALUES (:id)"), {"id": identity.hex})
        for identity, at in ((published, "10"), (detached, "11")):
            db.execute(
                text(
                    "INSERT INTO extraction_run (id, document_id, status, created_at) "
                    "VALUES (:id, :doc, 'completed', :at)"
                ),
                {"id": identity.hex, "doc": doc.hex, "at": f"2026-11-13 {at}:00:00"},
            )
        yield db, doc, other, published, detached
    engine.dispose()


@pytest.mark.parametrize("consumer", ["annotation", "index", "index_sweep", "validation"])
@pytest.mark.parametrize(
    "case",
    [
        "detached",
        "failed_detached",
        "no_job",
        "null_only",
        "other_document",
        "newer_null_job",
        "newer_publication",
        "timestamp_tie",
    ],
)
def test_consumers_select_published_generation(generations, consumer, case):
    db, doc, other, published, detached = generations
    expected = published
    if case == "failed_detached":
        db.execute(
            text("UPDATE extraction_run SET status='failed' WHERE id=:id"), {"id": detached.hex}
        )
    if case != "no_job":
        db.execute(
            text("INSERT INTO processing_job VALUES (:id, :doc, :run, :at)"),
            {
                "id": "1" * 32,
                "doc": (other if case == "other_document" else doc).hex,
                "run": None if case == "null_only" else published.hex,
                "at": "2026-11-13 10:00:00",
            },
        )
    if case in ("no_job", "null_only", "other_document"):
        expected = None
    if case in ("newer_null_job", "newer_publication", "timestamp_tie"):
        db.execute(
            text("INSERT INTO processing_job VALUES (:id, :doc, :run, :at)"),
            {
                "id": "2" * 32,
                "doc": doc.hex,
                "run": None if case == "newer_null_job" else detached.hex,
                "at": "2026-11-13 10:00:00" if case == "timestamp_tie" else "2026-11-13 12:00:00",
            },
        )
        if case != "newer_null_job":
            expected = detached
    if consumer == "annotation":
        run = latest_run(db, doc)
        actual = run.id if run is not None else None
    elif consumer == "index":
        actual = latest_run_id(db, doc)
    elif consumer == "index_sweep":
        # Include a second document so incorrect scalar correlation cannot hide.
        rows = db.execute(select(Document.id, _latest_run_subquery())).all()
        values: dict[UUID, UUID | None] = dict(rows)
        assert values[other] == (published if case == "other_document" else None)
        actual = values[doc]
    else:
        actual = current_run_id(db, doc)
    assert actual == expected
