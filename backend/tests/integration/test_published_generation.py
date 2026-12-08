"""Published-generation consumers against processed synthetic contracts, no models."""

from datetime import timedelta
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_annotation_api import EVAL, assign, make_task, process_contract

from qurylys.annotation.forms import latest_run
from qurylys.db.models import Document, ExtractionRun
from qurylys.retrieval import indexing
from qurylys.storage import LocalStorage
from qurylys.validation.service import current_run_id

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("status", ["completed", "partial", "failed"])
def test_detached_attempt_does_not_replace_published_prediction(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
    status: str,
) -> None:
    doc = process_contract(client, project_id, session_factory, storage, "contract_ru")
    did = UUID(doc)
    initial = client.get(f"/api/v1/documents/{doc}/fields").json()
    published = UUID(initial["extraction_run_id"])
    detached = uuid4()
    with session_factory.begin() as db:
        old = db.get_one(ExtractionRun, published)
        db.add(
            ExtractionRun(
                id=detached,
                document_id=did,
                pipeline_version="synthetic-unpublished",
                methods=["rule"],
                status=status,
                created_at=old.created_at + timedelta(seconds=1),
            )
        )
    task = make_task(client, project_id, [doc], "contract_v1", "assisted")
    assign(client, task["id"], doc)
    form = client.get(
        f"{EVAL}/tasks/{task['id']}/documents/{doc}/form",
        params={"annotator": "ann-a", "role": "A"},
    )
    assert form.status_code == 200, form.text
    assert form.json()["system"]["extraction_run_id"] == str(published)
    assert form.json()["system"]["fields"]
    assert client.get(f"/api/v1/documents/{doc}/fields").json() == initial
    score = client.post(f"{EVAL}/tasks/{task['id']}/score", json={})
    assert score.status_code == 201, score.text
    assert score.json()["run_ids"][doc]["extraction_run_id"] == str(published)
    with session_factory() as db:
        assert latest_run(db, did).id == published
        assert current_run_id(db, did) == published
        assert indexing.latest_run_id(db, did) == published
        assert (
            db.scalar(
                select(indexing._latest_run_subquery())
                .select_from(Document)
                .where(Document.id == did)
            )
            == published
        )
    # The stale task must refuse before text extraction, embedding or index mutations.
    text_source, index, embedder = (MagicMock() for _ in range(3))
    result = indexing.index_document(
        did,
        detached,
        session_factory=session_factory,
        storage=storage,
        index=index,
        embedder=embedder,
        text_source=text_source,
    )
    assert result.status == "superseded"
    text_source.assert_not_called()
    assert not index.mock_calls and not embedder.mock_calls
