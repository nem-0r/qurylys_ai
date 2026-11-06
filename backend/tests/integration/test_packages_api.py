"""Real project-fenced package snapshots, native title extraction and append-only decisions."""

import uuid

import pytest
from conftest import make_pdf
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from test_api_projects_documents import upload

from qurylys.db.models import Document
from qurylys.db.package_models import PackageDecision, PackageRun
from qurylys.packages import service

pytestmark = pytest.mark.integration


def checklist(client, project_id, items=None):
    body = {
        "name": "My list",
        "source": "User instructions",
        "items": items
        or [
            {"kind": "contract", "label": "Contract", "min_count": 1},
            {"kind": "boq", "label": "BoQ", "min_count": 1},
        ],
    }
    result = client.post(f"/api/v1/projects/{project_id}/package-templates", json=body)
    assert result.status_code == 201, result.text
    return result.json()


def start(client, project_id, template_id=None):
    result = client.post(
        f"/api/v1/projects/{project_id}/package-runs", json={"template_id": template_id}
    )
    assert result.status_code == 201, result.text
    return result.json()


def test_exact_missing_item_evidence_unknown_and_no_template_classification_only(
    client, project_id
):
    upload(client, project_id, make_pdf("CONTRACT 01"), "first.pdf")
    upload(client, project_id, make_pdf("Unrelated document"), "looks-like-boq.pdf")
    template = checklist(client, project_id)
    report = start(client, project_id, template["id"])
    requirements = report["current"]["requirements"]
    assert [(r["kind"], r["status"]) for r in requirements] == [
        ("contract", "present"),
        ("boq", "missing"),
    ]
    docs = {d["filename"]: d for d in report["current"]["documents"]}
    assert docs["looks-like-boq.pdf"]["status"] == "unclassified"
    evidence = docs["first.pdf"]["evidence"][0]
    assert evidence["source"] == "page_text" and evidence["page_no"] == 1 and evidence["bbox"]
    assert report["snapshot"]["template"]["user_defined"] is True
    plain = start(client, project_id)
    assert plain["current"]["classification_only"] is True
    assert plain["current"]["requirements"] == [] and plain["current"]["template"] is None


def test_versions_snapshots_and_decisions_are_immutable_cross_project_fenced(
    client, project_id, session_factory
):
    upload(client, project_id, make_pdf("Unknown title"))
    template = checklist(client, project_id)
    report = start(client, project_id, template["id"])
    row = report["current"]["documents"][0]
    path = (
        f"/api/v1/projects/{project_id}/package-runs/{report['id']}/rows/{row['row_id']}/decisions"
    )
    changed = client.post(
        path,
        json={
            "expected_seq": 0,
            "action": "reclassify",
            "classification": "boq",
            "comment": "Manual source inspection",
        },
    )
    assert changed.status_code == 201, changed.text
    body = changed.json()
    assert body["current"]["documents"][0]["classification"] == "boq"
    assert body["current"]["requirements"][1]["status"] == "present"
    assert body["snapshot"] == report["snapshot"]
    assert client.post(path, json={"expected_seq": 0, "action": "dismiss"}).status_code == 409
    dismissed = client.post(path, json={"expected_seq": 1, "action": "dismiss"})
    assert dismissed.status_code == 201
    assert dismissed.json()["current"]["requirements"][1]["status"] == "missing"
    confirmed = client.post(path, json={"expected_seq": 2, "action": "confirm"})
    assert (
        confirmed.status_code == 201
        and len(confirmed.json()["current"]["documents"][0]["history"]) == 3
    )
    version_body = {"name": template["name"], "items": [{"kind": "drawing", "label": "Drawing"}]}
    vpath = f"/api/v1/projects/{project_id}/package-templates/{template['id']}/versions"
    version = client.post(vpath, json=version_body)
    assert version.status_code == 201 and version.json()["version"] == 2
    assert client.post(vpath, json=version_body).status_code == 409
    old = client.get(f"/api/v1/projects/{project_id}/package-runs/{report['id']}").json()
    assert old["snapshot"]["template"]["version"] == 1
    other = client.post("/api/v1/projects", json={"name": "other"}).json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{other}/package-runs", json={"template_id": template["id"]}
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/projects/{other}/package-runs/{report['id']}").status_code == 404
    assert client.post(vpath.replace(project_id, other), json=version_body).status_code == 404
    missing_row = path.replace(row["row_id"], str(uuid.uuid4()))
    assert (
        client.post(missing_row, json={"expected_seq": 0, "action": "confirm"}).status_code == 404
    )
    assert (
        client.post(
            path.replace(project_id, other), json={"expected_seq": 3, "action": "confirm"}
        ).status_code
        == 404
    )
    with session_factory() as db:
        doc = db.get_one(Document, uuid.UUID(row["document_id"]))
        assert doc.doc_type == "unknown"  # package decisions do not change extraction metadata
        assert db.scalar(select(func.count()).select_from(PackageDecision)) == 3
        for table in ("package_template", "package_run", "package_decision"):
            with pytest.raises(DBAPIError):
                db.execute(text(f"UPDATE {table} SET id=id"))
            db.rollback()


def test_missing_or_changed_original_is_not_checked_and_cannot_be_reclassified(
    client, project_id, session_factory, storage
):
    receipt = upload(client, project_id, make_pdf("CONTRACT"), form={"doc_type": "contract"}).json()
    with session_factory() as db:
        key = db.get_one(Document, uuid.UUID(receipt["document_id"])).storage_key
    path = storage.local_path("originals", key)
    original = path.read_bytes()
    path.chmod(0o600)
    path.write_bytes(b"%PDF-corrupt")
    report = start(client, project_id)
    row = report["current"]["documents"][0]
    assert report["status"] == "failed" and row["status"] == "not_checked"
    assert row["reason"] == "original_mismatch" and row["classification"] == "unknown"
    decision = (
        f"/api/v1/projects/{project_id}/package-runs/{report['id']}/rows/{row['row_id']}/decisions"
    )
    assert (
        client.post(
            decision, json={"expected_seq": 0, "action": "reclassify", "classification": "contract"}
        ).status_code
        == 422
    )
    path.unlink()
    absent = start(client, project_id)["current"]["documents"][0]
    assert absent["reason"] == "original_unavailable"
    # Fixture storage only: restore the exact original, never synthesize a replacement.
    path.write_bytes(original)
    path.chmod(0o400)


def test_concurrent_upload_during_native_inspection_rejects_stale_snapshot(
    client, project_id, session_factory, monkeypatch
):
    upload(client, project_id, make_pdf("CONTRACT"))
    inspect = service.inspect_document

    def concurrent(row, storage):
        result = inspect(row, storage)
        upload(client, project_id, make_pdf("DRAWING"))
        return result

    monkeypatch.setattr(service, "inspect_document", concurrent)
    response = client.post(f"/api/v1/projects/{project_id}/package-runs", json={})
    assert response.status_code == 409, response.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(PackageRun)) == 0


def test_package_migration_matches_registered_models(engine):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from qurylys.db.session import Base

    def include_object(obj, name, type_, reflected, compare_to):
        if type_ == "table":
            return name.startswith("package_")
        return True

    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": include_object})
        assert compare_metadata(context, Base.metadata) == []
