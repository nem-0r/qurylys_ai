"""FieldOut.validation_status is derived from the newest completed validation run."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, event
from sqlalchemy.orm import Session, sessionmaker
from stubs import StubRunner
from test_api_projects_documents import upload
from test_findings_api import by_rule, findings, homoglyph_output, patch, validate

from qurylys.db.models import ExtractedField, FindingField
from qurylys.jobs.service import run_job
from qurylys.storage import LocalStorage

pytestmark = pytest.mark.integration


class Env:
    def __init__(
        self,
        client: TestClient,
        project_id: str,
        sf: sessionmaker[Session],
        storage: LocalStorage,
    ) -> None:
        self.client, self.project_id, self.sf, self.storage = client, project_id, sf, storage
        r = upload(client, project_id, make_pdf("c"), "c.pdf", form={"doc_type": "contract"})
        self.doc_id: str = r.json()["document_id"]
        self.run(r.json()["job_id"])

    def run(self, job_id: str) -> None:
        run_job(
            uuid.UUID(job_id),
            session_factory=self.sf,
            storage=self.storage,
            runner=StubRunner(homoglyph_output()),
        )

    def fields(self) -> dict[str, dict[str, Any]]:
        r = self.client.get(f"/api/v1/documents/{self.doc_id}/fields")
        assert r.status_code == 200, r.text
        return {f["field_name"]: f for f in r.json()["fields"]}

    def statuses(self) -> dict[str, str]:
        return {n: f["validation_status"] for n, f in self.fields().items()}

    def approve(self, name: str) -> None:
        f = self.fields()[name]
        r = self.client.post(
            f"/api/v1/documents/{self.doc_id}/fields/{f['id']}/reviews",
            json={"action": "approve", "expected_seq": f["review_seq"]},
        )
        assert r.status_code == 201, r.text

    def reprocess(self) -> None:
        r = self.client.post(f"/api/v1/documents/{self.doc_id}/reprocess")
        assert r.status_code == 202, r.text
        self.run(r.json()["id"])


@pytest.fixture
def env(
    client: TestClient,
    project_id: str,
    session_factory: sessionmaker[Session],
    storage: LocalStorage,
) -> Env:
    return Env(client, project_id, session_factory, storage)


def test_no_completed_run_is_unchecked(env: Env) -> None:
    assert set(env.statuses().values()) == {"unchecked"}


def test_warning_finding_marks_only_its_field(env: Env) -> None:
    validate(env.client, env.project_id)
    assert env.statuses() == {"contract_number": "warning", "total_amount": "ok"}


def test_dismissed_finding_is_ok(env: Env) -> None:
    validate(env.client, env.project_id)
    (f,) = by_rule(findings(env.client, env.project_id), "contract.number_homoglyph.v1")
    assert patch(env.client, f["id"], "dismissed", f["version"]).status_code == 200
    assert env.statuses()["contract_number"] == "ok"


def test_review_after_run_is_unchecked_until_revalidation(env: Env) -> None:
    validate(env.client, env.project_id)
    env.approve("contract_number")  # no automatic revalidation for approve
    assert env.statuses() == {"contract_number": "unchecked", "total_amount": "ok"}
    validate(env.client, env.project_id)
    assert env.statuses()["contract_number"] == "warning"


def test_correction_revalidates_and_reflects_new_run(env: Env) -> None:
    validate(env.client, env.project_id)
    f = env.fields()["contract_number"]
    r = env.client.post(
        f"/api/v1/documents/{env.doc_id}/fields/{f['id']}/reviews",
        json={"action": "correct", "value": "15/СМР-2025", "reason_code": "ocr_error",
              "expected_seq": 0},
    )  # fmt: skip
    assert r.status_code == 201 and r.json()["revalidation"]["status"] == "completed"
    assert env.statuses()["contract_number"] == "ok"  # homoglyph finding auto-resolved


def test_reprocess_is_unchecked_then_mapped_by_field_name(env: Env) -> None:
    validate(env.client, env.project_id)
    old_id = env.fields()["contract_number"]["id"]
    env.reprocess()
    assert env.fields()["contract_number"]["id"] != old_id
    assert set(env.statuses().values()) == {"unchecked"}
    validate(env.client, env.project_id)
    assert env.statuses()["contract_number"] == "warning"

    # a link that still points at the previous extraction run's field maps by field_name
    with env.sf() as db:
        db.execute(delete(FindingField))
        db.add(FindingField(
            finding_id=uuid.UUID(by_rule(
                findings(env.client, env.project_id), "contract.number_homoglyph.v1"
            )[0]["id"]),
            extracted_field_id=uuid.UUID(old_id),
        ))  # fmt: skip
        db.commit()
        assert db.get(ExtractedField, uuid.UUID(old_id)) is not None
    assert env.statuses()["contract_number"] == "warning"


def test_query_count_does_not_grow_with_fields(env: Env, engine: Engine) -> None:
    validate(env.client, env.project_id)
    sql: list[str] = []

    def hook(*args: object) -> None:
        sql.append(str(args[2]))

    event.listen(engine, "before_cursor_execute", hook)
    try:
        env.fields()
    finally:
        event.remove(engine, "before_cursor_execute", hook)
    # document, project, job run, fields(+evidence), reviews x2, validation: bounded
    assert len(sql) <= 14
    assert sum("FROM validation_run" in s or "FROM validation_finding" in s for s in sql) == 3
