"""Real HTTP export responses over persisted artifacts, with a read-only DB stand-in."""

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from qurylys.api.main import app
from qurylys.core.config import Settings
from qurylys.db.research_models import AnalysisRun, ExperimentRun
from qurylys.db.session import get_db
from qurylys.evaluation.export import read_export_bytes


@pytest.fixture
def exports(tmp_path, monkeypatch):
    from qurylys.api import auth

    monkeypatch.setattr(auth, "get_settings", lambda: Settings(api_token="export-secret"))
    run_id, analysis_id = uuid.uuid4(), uuid.uuid4()
    contents = {
        "condition_accuracy.csv": (
            b"analysis_variant,doc_type,condition,field_name,n_docs,accuracy,ci_low,ci_high\n"
            b"ALL,contract,RU_S,__macro__,2,0.125,0,0.25\n"
        ),
        "contrasts.csv": (
            b"analysis_variant,doc_type,contrast_id,family,field_name,estimate_pp\n"
            b"ALL,contract,C1,primary,__macro__,-0.123456789012\n"
        ),
    }
    for name, body in contents.items():
        (tmp_path / name).write_bytes(body)
    # Legacy on-disk JSON is not trusted merely because it exists.
    (tmp_path / "manifest.json").write_text('{"out_dir":"/private/secret","unverified":true}')
    manifest = {
        "out_dir": str(tmp_path),
        "is_pilot": True,
        "files": {
            name: {"sha256": hashlib.sha256(body).hexdigest(), "rows": 1}
            for name, body in contents.items()
        },
    }
    run = SimpleNamespace(id=run_id, kind="pilot")
    analysis = SimpleNamespace(
        id=analysis_id,
        experiment_run_id=run_id,
        export_manifest=manifest,
        scoring_version="test",
        analysis_plan_sha256="a" * 64,
        code_commit="abc",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        variant="ALL",
    )
    state = {"exists": True, "analysis": analysis}

    class Rows(list):
        def first(self):
            return self[0] if self else None

    class Db:
        def get(self, model, identity):
            if model is ExperimentRun:
                return run if state["exists"] and identity == run_id else None
            if model is AnalysisRun:
                return state["analysis"] if identity == analysis_id else None
            raise AssertionError("unexpected DB read")

        def scalars(self, _statement):
            return Rows([state["analysis"]] if state["analysis"] else [])

    app.dependency_overrides[get_db] = lambda: Db()
    client = TestClient(app, headers={"Authorization": "Bearer export-secret"})
    try:
        yield (
            client,
            f"/api/v1/research/runs/{run_id}",
            state,
            contents,
            manifest,
            run_id,
            analysis_id,
        )
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)


def test_csv_download_is_exact_authenticated_and_pinned(exports):
    client, base, state, contents, _, run_id, analysis_id = exports
    response = client.get(f"{base}/exports/condition_accuracy.csv?analysis_id={analysis_id}")
    assert response.status_code == 200
    assert response.content == contents["condition_accuracy.csv"]
    assert response.headers["content-type"].startswith("text/csv")
    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="qurylys-{run_id}-condition_accuracy.csv"'
    )
    assert response.headers["etag"] == f'"{hashlib.sha256(response.content).hexdigest()}"'
    assert response.headers["cache-control"] == "no-store"
    assert (
        client.get(
            f"{base}/exports/condition_accuracy.csv", headers={"Authorization": "Bearer wrong"}
        ).status_code
        == 401
    )
    assert (
        client.get(f"{base}/exports/condition_accuracy.csv?analysis_id={uuid.uuid4()}").status_code
        == 404
    )
    state["analysis"].experiment_run_id = uuid.uuid4()
    assert (
        client.get(f"{base}/exports/condition_accuracy.csv?analysis_id={analysis_id}").status_code
        == 404
    )


def test_json_download_has_verified_results_and_sanitized_provenance(exports):
    client, base, _, _, _, run_id, _ = exports
    response = client.get(f"{base}/exports/analysis.json")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["run_id"] == str(run_id) and body["is_pilot"]
    assert body["condition_accuracy"][0]["accuracy"] == "0.125"
    assert body["contrasts"][0]["estimate_pp"] == "-0.123456789012"
    assert "condition_accuracy.csv" in body["exports"]
    receipt = client.get(f"{base}/exports/manifest.json")
    assert receipt.status_code == 200
    assert receipt.json()["files"]["condition_accuracy.csv"]["rows"] == 1
    assert "out_dir" not in receipt.text and "/private/secret" not in receipt.text
    assert "unverified" not in receipt.text


def test_missing_run_analysis_file_and_modified_hash_are_explicit(exports):
    client, base, state, _, manifest, _, _ = exports
    state["exists"] = False
    assert client.get(f"{base}/exports/analysis.json").status_code == 404
    state["exists"] = True
    saved = state["analysis"]
    state["analysis"] = None
    response = client.get(f"{base}/exports/analysis.json")
    assert response.status_code == 404 and response.json()["type"].endswith("analysis-not-found")
    state["analysis"] = saved
    assert client.get(f"{base}/exports/not-allowed.csv").status_code == 404
    path = Path(manifest["out_dir"]) / "condition_accuracy.csv"
    path.write_text("modified")
    for filename in ("condition_accuracy.csv", "analysis.json"):
        response = client.get(f"{base}/exports/{filename}")
        assert response.status_code == 409
        assert response.json()["type"].endswith("analysis-export-unavailable")
        assert str(path) not in response.text
    path.unlink()
    assert client.get(f"{base}/exports/condition_accuracy.csv").status_code == 409


def test_export_allowlist_and_symlink_containment(exports, tmp_path):
    client, base, _, contents, manifest, _, _ = exports
    outside = tmp_path.parent / f"outside-{uuid.uuid4()}.csv"
    outside.write_bytes(contents["condition_accuracy.csv"])
    try:
        path = Path(manifest["out_dir"]) / "condition_accuracy.csv"
        path.unlink()
        path.symlink_to(outside)
        assert client.get(f"{base}/exports/condition_accuracy.csv").status_code == 409
        for name in ("../condition_accuracy.csv", str(outside), "manifest.json"):
            with pytest.raises(ValueError, match="Unsupported"):
                read_export_bytes(manifest, name)
        assert client.get(f"{base}/exports/..%2Fcondition_accuracy.csv").status_code == 404
    finally:
        outside.unlink()


def test_export_reads_are_bounded_and_never_wait_on_special_files(exports, monkeypatch):
    import os

    from qurylys.evaluation import export

    client, base, _, _, manifest, _, _ = exports
    monkeypatch.setattr(export, "MAX_EXPORT_BYTES", 16)
    assert client.get(f"{base}/exports/condition_accuracy.csv").status_code == 409
    path = Path(manifest["out_dir"]) / "condition_accuracy.csv"
    path.unlink()
    path.mkdir()
    assert client.get(f"{base}/exports/condition_accuracy.csv").status_code == 409
    path.rmdir()
    os.mkfifo(path)
    assert client.get(f"{base}/exports/condition_accuracy.csv").status_code == 409


def test_json_table_read_has_a_row_bound(exports, monkeypatch):
    from qurylys.evaluation import export

    client, base, *_ = exports
    monkeypatch.setattr(export, "MAX_EXPORT_ROWS", 0)
    assert client.get(f"{base}/exports/analysis.json").status_code == 409


@pytest.mark.parametrize("bad", [None, [], "bad", {"files": []}, {"files": None}])
def test_malformed_persisted_manifest_is_an_explicit_conflict(exports, bad):
    client, base, state, *_ = exports
    state["analysis"].export_manifest = bad
    for suffix in (
        "analysis",
        "exports/analysis.json",
        "exports/manifest.json",
        "exports/condition_accuracy.csv",
    ):
        response = client.get(f"{base}/{suffix}")
        assert response.status_code == 409
        assert response.json()["type"].endswith("analysis-export-unavailable")
