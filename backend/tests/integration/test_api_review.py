import uuid

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner, sample_output
from test_api_projects_documents import upload

from qurylys.db.models import ExtractedField, FieldReview
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


@pytest.fixture
def processed(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> tuple[str, dict[str, dict]]:  # type: ignore[type-arg]
    body = upload(client, project_id, make_pdf("review")).json()
    run_job(
        uuid.UUID(body["job_id"]),
        session_factory=session_factory,
        storage=storage,
        runner=StubRunner(),
    )
    return body["document_id"], fields_by_name(client, body["document_id"])


def fields_by_name(client: TestClient, doc_id: str) -> dict[str, dict]:  # type: ignore[type-arg]
    return {
        f["field_name"]: f
        for f in client.get(f"/api/v1/documents/{doc_id}/fields").json()["fields"]
    }


def review(client: TestClient, doc_id: str, field_id: str, **body: object):  # type: ignore[no-untyped-def]
    return client.post(f"/api/v1/documents/{doc_id}/fields/{field_id}/reviews", json=body)


def test_correct_is_append_only_and_prediction_is_untouched(
    client: TestClient,
    processed: tuple[str, dict],
    session_factory: sessionmaker[Session],  # type: ignore[type-arg]
) -> None:
    doc_id, fields = processed
    amount = fields["total_amount"]
    with session_factory() as s:
        before = s.get(ExtractedField, uuid.UUID(amount["id"]))
        snapshot = (before.raw_value, before.normalized_value, before.normalized_decimal)  # type: ignore[union-attr]

    r = review(
        client,
        doc_id,
        amount["id"],
        action="correct",
        expected_seq=0,
        value="1 300 000,5",
        reason_code="wrong_value",
        comment="typo",
    )
    assert r.status_code == 201, r.text
    assert r.json()["seq"] == 1
    assert r.json()["corrected_value"] == "1300000.50"
    r2 = review(
        client,
        doc_id,
        amount["id"],
        action="correct",
        expected_seq=1,
        value="1400000",
        reason_code="ocr_error",
    )
    assert r2.status_code == 201 and r2.json()["seq"] == 2

    after = fields_by_name(client, doc_id)["total_amount"]
    assert after["normalized_value"] == "1250000.00"
    assert after["current_value"] == "1400000.00"
    assert after["review_seq"] == 2
    assert [x["seq"] for x in after["reviews"]] == [1, 2]
    with session_factory() as s:
        row = s.get(ExtractedField, uuid.UUID(amount["id"]))
        assert (row.raw_value, row.normalized_value, row.normalized_decimal) == snapshot  # type: ignore[union-attr]


def test_review_validation_and_conflicts(client: TestClient, processed: tuple[str, dict]) -> None:  # type: ignore[type-arg]
    doc_id, fields = processed
    fid = fields["total_amount"]["id"]
    assert (
        review(
            client, doc_id, fid, action="correct", expected_seq=0, reason_code="other"
        ).status_code
        == 422
    )  # no value
    assert (
        review(client, doc_id, fid, action="correct", expected_seq=0, value="1").status_code == 422
    )  # no reason
    assert (
        review(
            client, doc_id, fid, action="correct", expected_seq=0, value="abc", reason_code="other"
        ).status_code
        == 422
    )
    assert (
        review(
            client,
            doc_id,
            fid,
            action="correct",
            expected_seq=0,
            value="1 250 000",
            reason_code="other",
        ).status_code
        == 422
    )  # no change
    assert (
        review(client, doc_id, fid, action="correct", value="5", reason_code="other").status_code
        == 422
    )  # expected_seq required
    assert (
        review(
            client, doc_id, fid, action="correct", expected_seq=0, value="5", reason_code="bogus"
        ).status_code
        == 422
    )
    assert (
        review(
            client, doc_id, fid, action="correct", expected_seq=3, value="5", reason_code="other"
        ).status_code
        == 409
    )
    assert (
        review(client, doc_id, str(uuid.uuid4()), action="approve", expected_seq=0).status_code
        == 404
    )
    assert (
        review(
            client, doc_id, fid, action="correct", expected_seq=0, value="5", reason_code="other"
        ).status_code
        == 201
    )
    stale = review(client, doc_id, fid, action="approve", expected_seq=0)
    assert stale.status_code == 409
    assert stale.json()["latest_seq"] == 1
    assert fields_by_name(client, doc_id)["total_amount"]["review_seq"] == 1


def test_approve_is_idempotent_and_reject(
    client: TestClient, processed: tuple[str, dict], session_factory: sessionmaker[Session]
) -> None:  # type: ignore[type-arg]
    doc_id, fields = processed
    fid = fields["contract_number"]["id"]
    first = review(client, doc_id, fid, action="approve", expected_seq=0)
    again = review(client, doc_id, fid, action="approve", expected_seq=1)
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(FieldReview)) == 1
    rej = review(client, doc_id, fid, action="reject", expected_seq=1, reason_code="wrong_field")
    assert rej.status_code == 201
    assert fields_by_name(client, doc_id)["contract_number"]["current_value"] is None


def test_review_rows_cannot_be_updated_via_api_and_are_unique_per_seq(
    client: TestClient,
    processed: tuple[str, dict],
    session_factory: sessionmaker[Session],  # type: ignore[type-arg]
) -> None:
    doc_id, fields = processed
    fid = fields["total_amount"]["id"]
    r = review(client, doc_id, fid, action="approve", expected_seq=0)
    put = client.put(f"/api/v1/documents/{doc_id}/fields/{fid}/reviews/{r.json()['id']}", json={})
    assert put.status_code in (404, 405)
    dup_seq = (
        "INSERT INTO field_review (id, document_id, field_name, seq, extracted_field_id, action)"
        " SELECT gen_random_uuid(), document_id, field_name, seq, extracted_field_id, action"
        " FROM field_review"
    )
    with session_factory() as s, pytest.raises(DBAPIError):
        s.execute(text(dup_seq))


def test_reviews_survive_reprocess_and_new_prediction_is_candidate(
    client: TestClient,
    processed: tuple[str, dict],
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> None:
    doc_id, fields = processed
    amount_id = fields["total_amount"]["id"]
    assert review(client, doc_id, amount_id, action="approve", expected_seq=0).status_code == 201
    corrected_no = fields["contract_number"]["id"]
    assert (
        review(
            client,
            doc_id,
            corrected_no,
            action="correct",
            expected_seq=0,
            value="99/24",
            reason_code="wrong_value",
        ).status_code
        == 201
    )

    # Reprocess: a second job for the same document whose run predicts a different amount.
    from qurylys.db.ids import new_id
    from qurylys.db.models import ProcessingJob
    from qurylys.jobs import state

    with session_factory() as s:
        job = ProcessingJob(id=new_id(), document_id=uuid.UUID(doc_id), kind="reprocess")
        s.add(job)
        s.flush()
        state.transition(s, job.id, state.QUEUED)
        s.commit()
        job_id = job.id
    runner = StubRunner(sample_output(amount="1260000.0000"))
    run_job(job_id, session_factory=session_factory, storage=storage, runner=runner)

    now = fields_by_name(client, doc_id)
    amount = now["total_amount"]
    assert amount["id"] != amount_id  # field of the new run
    assert amount["current_value"] == "1250000.00"  # approved value stays current
    assert amount["candidate_value"] == "1260000.00"
    assert amount["review_seq"] == 1
    number = now["contract_number"]
    assert number["current_value"] == "99/24"
    assert number["candidate_value"] is None  # same prediction as before: nothing new
    assert len(number["reviews"]) == 1

    # Reviewing the new run's field continues the same sequence.
    r = review(
        client,
        doc_id,
        amount["id"],
        action="correct",
        expected_seq=1,
        value="1260000",
        reason_code="other",
    )
    assert r.status_code == 201 and r.json()["seq"] == 2
