"""Durable publication fencing and idempotent completed-index shortcut."""
# ruff: noqa: F811

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker
from test_b3_research_recovery import _start_run
from test_idx_pipeline import (
    do_index,
    index,  # noqa: F401  (fixture re-export)
    make_doc,
    pdf_with,
    process,
)
from test_research_pipeline import pilot_setup, sf  # noqa: F401 (fixture re-export)

from qurylys.db.dispatch import claim_dispatch, release_dispatch
from qurylys.db.models import Document, TaskDispatchLease
from qurylys.research.reconciler import reconcile_runs
from qurylys.retrieval import indexing
from qurylys.retrieval.embedder import HashingEmbedder
from qurylys.retrieval.store import QdrantIndex
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


def test_research_ticks_share_a_durable_dispatch_lease(sf):
    _dataset, _config, run = pilot_setup(sf)
    _start_run(sf, run)

    def failed(_run):
        raise ConnectionError("synthetic publish failure")

    assert reconcile_runs(sf, failed) == []
    published = []
    assert reconcile_runs(sf, published.append) == [run]
    assert reconcile_runs(sf, published.append) == []
    assert published == [run]
    with sf.begin() as session:
        session.execute(
            update(TaskDispatchLease)
            .where(TaskDispatchLease.target_id == run)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert reconcile_runs(sf, published.append) == [run]


def test_concurrent_claims_and_expired_owner_cannot_release_replacement(session_factory):
    target = uuid.uuid4()
    barrier = Barrier(2)

    def claim():
        barrier.wait(timeout=5)
        return claim_dispatch(session_factory, "index", target)

    with ThreadPoolExecutor(max_workers=2) as workers:
        tokens = list(workers.map(lambda _: claim(), range(2)))
    owned = [token for token in tokens if token is not None]
    assert len(owned) == 1
    with session_factory.begin() as session:
        session.execute(
            update(TaskDispatchLease)
            .where(TaskDispatchLease.target_id == target)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    replacement = claim_dispatch(session_factory, "index", target)
    assert replacement is not None and replacement != owned[0]
    release_dispatch(session_factory, "index", target, owned[0])
    assert claim_dispatch(session_factory, "index", target) is None
    release_dispatch(session_factory, "index", target, replacement)
    assert claim_dispatch(session_factory, "index", target) is not None


def test_repeated_index_sweep_is_bounded_and_failed_publication_is_retryable(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
):
    pid = client.post("/api/v1/projects", json={"name": "Synthetic dispatch"}).json()["id"]
    doc_id, job = make_doc(client, pid, pdf_with("Synthetic contract text"), "dispatch.pdf")
    run = process(session_factory, storage, job)
    with session_factory.begin() as session:
        session.execute(
            update(Document)
            .where(Document.id == doc_id)
            .values(updated_at=datetime.now(UTC) - timedelta(hours=1))
        )

    def broken(*_args):
        raise ConnectionError("synthetic broker failure")

    assert indexing.sweep_unindexed(session_factory, broken, verify=False) == 0
    calls = []

    def enqueue(d, r):
        calls.append((d, r))

    assert indexing.sweep_unindexed(session_factory, enqueue, verify=False) == 1
    assert indexing.sweep_unindexed(session_factory, enqueue, verify=False) == 0
    assert calls == [(doc_id, run)]
    with session_factory.begin() as session:
        session.execute(
            update(TaskDispatchLease)
            .where(TaskDispatchLease.target_id == run)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert indexing.sweep_unindexed(session_factory, enqueue, verify=False) == 1


def test_completed_target_skips_expensive_work_but_collection_loss_rebuilds(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
):
    pid = client.post("/api/v1/projects", json={"name": "Synthetic index reuse"}).json()["id"]
    doc_id, job = make_doc(
        client, pid, pdf_with("Synthetic reusable foundation granite"), "reuse.pdf"
    )
    run = process(session_factory, storage, job)
    first = do_index(session_factory, storage, index, doc_id, run)
    assert first.chunks > 0

    def forbidden(*_args):
        raise AssertionError("completed generation re-extracted")

    repeated = do_index(session_factory, storage, index, doc_id, run, forbidden)
    assert repeated.status == "indexed" and repeated.chunks == first.chunks
    index.drop_collection(indexing.Corpus.PROJECT_DOCS)
    rebuilt = do_index(session_factory, storage, index, doc_id, run)
    assert rebuilt.status == "indexed" and rebuilt.chunks == first.chunks
    with session_factory() as session:
        assert (
            session.scalar(select(Document.index_status).where(Document.id == doc_id)) == "indexed"
        )


def test_same_count_wrong_generation_is_not_treated_as_healthy(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    index: QdrantIndex,
):
    pid = client.post("/api/v1/projects", json={"name": "Synthetic restored index"}).json()["id"]
    doc_id, job = make_doc(client, pid, pdf_with("Synthetic foundation granite"), "restored.pdf")
    run = process(session_factory, storage, job)
    first = do_index(session_factory, storage, index, doc_id, run)
    assert first.chunks == 1
    chunks = indexing.build_chunks(
        [(1, "Synthetic older foundation granite")],
        project_id=pid,
        document_id=str(doc_id),
        title="restored.pdf",
        run_id=uuid.uuid4(),
        index_version="obsolete-version",
    )
    index.drop_collection(indexing.Corpus.PROJECT_DOCS)
    embedder = HashingEmbedder()
    index.ensure_collection(indexing.Corpus.PROJECT_DOCS, embedder.dim)
    index.upsert(chunks, embedder.embed_documents([chunk.text for chunk in chunks]))
    assert index.count(indexing.Corpus.PROJECT_DOCS, doc_id=str(doc_id)) == first.chunks
    with session_factory.begin() as session:
        session.execute(
            update(Document)
            .where(Document.id == doc_id)
            .values(updated_at=datetime.now(UTC) - timedelta(hours=1))
        )
    published = []
    assert (
        indexing.sweep_unindexed(
            session_factory,
            lambda d, r: published.append((d, r)),
            index=index,
        )
        == 1
    )
    assert published == [(doc_id, run)]


def test_purge_removes_only_leases_expired_more_than_a_day_ago(session_factory):
    from qurylys.db.dispatch import purge_expired_dispatch_leases

    now = datetime.now(UTC)
    ids = {name: uuid.uuid4() for name in ("old", "recent", "live")}
    offsets = {
        "old": timedelta(days=-2),
        "recent": timedelta(hours=-1),
        "live": timedelta(minutes=10),
    }
    with session_factory.begin() as session:
        for name, target in ids.items():
            session.add(
                TaskDispatchLease(
                    kind="index",
                    target_id=target,
                    token=uuid.uuid4(),
                    expires_at=now + offsets[name],
                )
            )
    assert purge_expired_dispatch_leases(session_factory) >= 1
    with session_factory() as session:
        left = {
            row.target_id
            for row in session.scalars(
                select(TaskDispatchLease).where(TaskDispatchLease.target_id.in_(ids.values()))
            )
        }
    assert left == {ids["recent"], ids["live"]}
    with session_factory.begin() as session:
        session.query(TaskDispatchLease).filter(
            TaskDispatchLease.target_id.in_(ids.values())
        ).delete()


def test_research_reconciler_gives_up_after_capped_republishes(sf):
    from qurylys.db.research_models import ExperimentRun
    from qurylys.research import reconciler

    _dataset, _config, run = pilot_setup(sf)
    _start_run(sf, run)
    published: list = []

    def expire() -> None:
        with sf.begin() as session:
            session.execute(
                update(TaskDispatchLease)
                .where(TaskDispatchLease.target_id == run)
                .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )

    for _ in range(reconciler.MAX_REPUBLISHES):
        assert reconcile_runs(sf, published.append) == [run]
        expire()
    assert len(published) == reconciler.MAX_REPUBLISHES
    # A failed publish is un-counted: it must not eat into the budget.
    assert reconcile_runs(sf, lambda _r: (_ for _ in ()).throw(ConnectionError("down"))) == []
    expire()
    # Sixth publication would exceed the cap: the run is failed with a reason, not published.
    assert reconcile_runs(sf, published.append) == []
    assert len(published) == reconciler.MAX_REPUBLISHES
    with sf() as session:
        row = session.get(ExperimentRun, run)
        assert row.status == "failed"
        assert row.failure_reason == reconciler.GIVE_UP_REASON
        assert row.finished_at is not None
    expire()
    assert reconcile_runs(sf, published.append) == []  # failed runs are never republished
