"""Archive is reversible organization, and settings changes are partial and audited."""

import json
import uuid

import pytest
from conftest import make_pdf
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_api_projects_documents import upload

from qurylys.db.audit_models import AuditEvent

pytestmark = pytest.mark.integration


def test_archive_filter_keysets_counts_and_data_remain_accessible(client: TestClient) -> None:
    ids = [client.post("/api/v1/projects", json={"name": f"P{i}"}).json()["id"] for i in range(3)]
    accepted = upload(client, ids[1], make_pdf("archived document")).json()
    archived = client.post(f"/api/v1/projects/{ids[1]}/archive")
    assert archived.status_code == 200 and archived.json()["archived_at"]
    assert archived.json()["document_count"] == 1
    active = client.get("/api/v1/projects?limit=1").json()
    assert [row["id"] for row in active["items"]] == [ids[2]]
    second = client.get(f"/api/v1/projects?limit=1&cursor={active['next_cursor']}").json()
    assert [row["id"] for row in second["items"]] == [ids[0]]
    assert second["next_cursor"] is None
    only_archived = client.get("/api/v1/projects?archived=archived").json()["items"]
    assert len(only_archived) == 1 and only_archived[0]["id"] == ids[1]
    assert only_archived[0]["document_count"] == 1
    assert len(client.get("/api/v1/projects?archived=all").json()["items"]) == 3
    assert client.get(f"/api/v1/projects/{ids[1]}").status_code == 200
    assert client.get(f"/api/v1/documents/{accepted['document_id']}/file").status_code == 200
    assert len(client.get(f"/api/v1/projects/{ids[1]}/documents").json()["items"]) == 1
    # Archive grants no read-only authorization policy; normal operations remain usable.
    assert upload(client, ids[1], make_pdf("another archived upload")).status_code == 202
    assert client.get("/api/v1/projects?archived=unknown").status_code == 422


def test_archive_restore_idempotence_and_private_audit(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    route = f"/api/v1/projects/{project_id}"
    first = client.post(f"{route}/archive").json()
    assert client.post(f"{route}/archive").json()["archived_at"] == first["archived_at"]
    assert client.post(f"{route}/restore").json()["archived_at"] is None
    assert client.post(f"{route}/restore").json()["archived_at"] is None
    with session_factory() as session:
        rows = list(
            session.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.project_id == uuid.UUID(project_id),
                    AuditEvent.event_type == "project.archived",
                )
                .order_by(AuditEvent.id)
            )
        )
    assert [row.payload for row in rows] == [{"archived": True}, {"archived": False}]
    assert all(row.actor == "local" for row in rows)


def test_patch_is_partial_and_never_implicitly_enables_hosted(
    client: TestClient, project_id: str, session_factory: sessionmaker[Session]
) -> None:
    route = f"/api/v1/projects/{project_id}"
    renamed = client.patch(
        route, json={"name": "  PRIVATE NAME  ", "description": "PRIVATE DESCRIPTION"}
    )
    assert renamed.status_code == 200 and renamed.json()["name"] == "PRIVATE NAME"
    assert renamed.json()["allow_hosted_llm"] is False
    assert client.patch(route, json={"allow_hosted_llm": True}).json()["name"] == "PRIVATE NAME"
    assert client.patch(route, json={"description": None}).json()["allow_hosted_llm"] is True
    assert client.patch(route, json={}).status_code == 200
    assert client.patch(route, json={"description": None}).status_code == 200
    with session_factory() as session:
        rows = list(
            session.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.project_id == uuid.UUID(project_id),
                    AuditEvent.event_type == "project.settings_changed",
                )
                .order_by(AuditEvent.id)
            )
        )
    assert [r.payload for r in rows] == [
        {"changed_fields": ["description", "name"]},
        {"changed_fields": ["allow_hosted_llm"]},
        {"changed_fields": ["description"]},
    ]
    assert "PRIVATE" not in json.dumps([r.payload for r in rows])


@pytest.mark.parametrize(
    "patch",
    [
        {"name": None},
        {"name": "  "},
        {"allow_hosted_llm": None},
        {"allow_hosted_llm": "true"},
        {"archived_at": None},
        {"description": "x" * 2001},
    ],
)
def test_invalid_patch_has_no_effect(
    client: TestClient, project_id: str, patch: dict[str, object]
) -> None:
    route = f"/api/v1/projects/{project_id}"
    before = client.get(route).json()
    assert client.patch(route, json=patch).status_code == 422
    assert client.get(route).json() == before


def test_missing_project_management_routes(client: TestClient) -> None:
    route = f"/api/v1/projects/{uuid.uuid4()}"
    assert client.patch(route, json={"name": "missing"}).status_code == 404
    assert client.post(f"{route}/archive").status_code == 404
    assert client.post(f"{route}/restore").status_code == 404
