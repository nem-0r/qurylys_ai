"""Research API: experiments, freeze, runs, progress and call pagination."""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from test_research_pipeline import (  # noqa: F401  (fixture re-exports)
    FREEZE_IN,
    PARAMS,
    PILOT_DIR,
    SCHEMA,
    TEMPLATE,
    StubLlm,
    final_dataset,
    load_dataset,
    sf,
)

from qurylys.api.main import app
from qurylys.api.v1.research import get_run_enqueuer
from qurylys.db.session import get_db
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.runner import RunnerSettings, execute_run

pytestmark = pytest.mark.integration

BODY: dict[str, Any] = {
    "name": "api-exp",
    "prompt_version": "v1",
    "provider": "mock",
    "model_id": "mock-1",
    "params": PARAMS,
    "prompt_template_text": TEMPLATE,
    "output_schema": SCHEMA,
}


@pytest.fixture
def api(sf: sessionmaker[Session]) -> Iterator[tuple[TestClient, list[uuid.UUID]]]:  # noqa: F811
    enqueued: list[uuid.UUID] = []

    def _db() -> Iterator[Session]:
        with sf() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_run_enqueuer] = lambda: enqueued.append
    yield TestClient(app), enqueued
    app.dependency_overrides.clear()


def _problem(r: Any, status: int, slug: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body: dict[str, Any] = r.json()
    assert body["type"].endswith(slug)
    return body


def test_experiment_lifecycle_and_problem_json(
    api: tuple[TestClient, list[uuid.UUID]],
    sf: sessionmaker[Session],  # noqa: F811
) -> None:
    client, enqueued = api
    r = client.post("/api/v1/research/experiments", json=BODY)
    assert r.status_code == 201
    exp = r.json()
    assert exp["status"] == "draft" and exp["call_order_seed"] > 0 and exp["freeze_sha256"] is None
    assert r.headers["location"].endswith(exp["id"])

    _problem(client.post("/api/v1/research/experiments", json=BODY), 409, "duplicate-experiment")
    bad = {**BODY, "name": "x", "prompt_template_text": {"contract": {"system": "s", "user": "no"}}}
    _problem(client.post("/api/v1/research/experiments", json=bad), 409, "research-error")
    _problem(
        client.post("/api/v1/research/experiments", json={"name": "x"}), 422, "validation-error"
    )
    _problem(client.get(f"/api/v1/research/experiments/{uuid.uuid4()}"), 404, "not-found")

    listing = client.get("/api/v1/research/experiments").json()
    assert [i["id"] for i in listing["items"]] == [exp["id"]]

    # no dataset exists yet -> run creation is a clean problem, not a 500
    _problem(
        client.post(f"/api/v1/research/experiments/{exp['id']}/runs", json={"kind": "pilot"}),
        409,
        "research-error",
    )
    load_dataset(sf)
    r = client.post(f"/api/v1/research/experiments/{exp['id']}/runs", json={"kind": "pilot"})
    assert r.status_code == 201, r.text
    run = r.json()
    assert (run["kind"], run["status"], run["planned_calls"]) == ("pilot", "planned", 90)

    prog = client.get(f"/api/v1/research/runs/{run['id']}").json()
    assert prog["by_status"] == {"pending": 90, "started": 0, "terminal": 0}
    assert prog["by_outcome"] == {}

    # final refused: config not frozen (problem+json with details)
    p = _problem(
        client.post(f"/api/v1/research/experiments/{exp['id']}/runs", json={"kind": "final"}),
        409,
        "research-error",
    )
    assert p["title"]

    # freeze refused for a bad hash, with details
    bad_freeze = client.post(
        f"/api/v1/research/experiments/{exp['id']}/freeze",
        json={"normalization_sha256": "x"},
    )
    assert "normalization_sha256" in _problem(bad_freeze, 409, "freeze-refused")["details"][0]

    # control endpoints
    r = client.post(f"/api/v1/research/runs/{run['id']}/start")
    assert r.status_code == 202 and enqueued == [uuid.UUID(run["id"])]
    _problem(client.post(f"/api/v1/research/runs/{run['id']}/pause"), 409, "invalid-run-transition")
    _problem(client.get(f"/api/v1/research/runs/{uuid.uuid4()}"), 404, "not-found")

    # execute 20 calls, then read progress and page through calls
    execute_run(
        sf,
        uuid.UUID(run["id"]),
        provider_factory=StubLlm(),
        ledger=DbLedgerWriter(sf),
        settings=RunnerSettings(sleep=lambda _s: None),
        max_calls=20,
    )
    prog = client.get(f"/api/v1/research/runs/{run['id']}").json()
    assert prog["status"] == "in_progress"
    assert prog["by_status"]["terminal"] == 20 and prog["by_outcome"] == {"ok": 20}

    seen: list[int] = []
    cursor: str | None = None
    while True:
        url = f"/api/v1/research/runs/{run['id']}/calls?limit=40" + (
            f"&cursor={cursor}" if cursor else ""
        )
        page = client.get(url).json()
        seen += [c["order_position"] for c in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == list(range(90))
    first = client.get(f"/api/v1/research/runs/{run['id']}/calls?limit=1&include_raw=true").json()
    assert first["items"][0]["raw_text"] and first["items"][0]["outcome"] == "ok"
    done = client.get(f"/api/v1/research/runs/{run['id']}/calls?status=terminal&limit=200").json()
    assert len(done["items"]) == 20
    _problem(
        client.get(f"/api/v1/research/runs/{run['id']}/calls?cursor=%%%"), 400, "invalid-cursor"
    )

    r = client.post(f"/api/v1/research/runs/{run['id']}/pause")
    assert r.json()["status"] == "paused"
    r = client.post(f"/api/v1/research/runs/{run['id']}/resume")
    assert r.status_code == 202 and r.json()["status"] == "in_progress"
    assert client.post(f"/api/v1/research/runs/{run['id']}/cancel").json()["status"] == "cancelled"


def test_freeze_and_final_run_over_api(
    api: tuple[TestClient, list[uuid.UUID]],
    sf: sessionmaker[Session],  # noqa: F811
    tmp_path: Any,
) -> None:
    client, _ = api
    load_dataset(sf)
    final_ds = final_dataset(sf, tmp_path)
    exp = client.post("/api/v1/research/experiments", json={**BODY, "name": "api-final"}).json()
    pilot = client.post(
        f"/api/v1/research/experiments/{exp['id']}/runs",
        json={"kind": "pilot", "dataset_id": str(next_pilot_id(sf))},
    ).json()
    execute_run(
        sf,
        uuid.UUID(pilot["id"]),
        provider_factory=StubLlm(),
        ledger=DbLedgerWriter(sf),
        settings=RunnerSettings(sleep=lambda _s: None),
    )
    r = client.post(
        f"/api/v1/research/experiments/{exp['id']}/freeze",
        json={**FREEZE_IN, "dataset_id": str(final_ds), "frozen_by": "tester"},
    )
    assert r.status_code == 200, r.text
    frozen = r.json()
    assert frozen["status"] == "frozen" and len(frozen["freeze_sha256"]) == 64
    assert frozen["freeze_manifest"]["dataset"]["dataset_id"] == str(final_ds)
    _problem(
        client.post(f"/api/v1/research/experiments/{exp['id']}/freeze", json={**FREEZE_IN}),
        409,
        "config-frozen",
    )
    r = client.post(f"/api/v1/research/experiments/{exp['id']}/runs", json={"kind": "final"})
    assert r.status_code == 201 and r.json()["planned_calls"] == 540
    _problem(
        client.post(f"/api/v1/research/experiments/{exp['id']}/runs", json={"kind": "final"}),
        409,
        "run-refused",
    )


def next_pilot_id(sf: Callable[[], Session]) -> uuid.UUID:  # noqa: F811
    from sqlalchemy import select

    from qurylys.db.research_models import ResearchDataset

    with sf() as s:
        return s.scalars(select(ResearchDataset.id).where(ResearchDataset.kind == "pilot")).one()


def test_research_lab_ui_endpoints(
    api: tuple[TestClient, list[uuid.UUID]],
    sf: sessionmaker[Session],  # noqa: F811
    tmp_path: Any,
) -> None:
    from qurylys.research.analysis import run_analysis
    from qurylys.research.scoring_stage import score_run

    client, _ = api
    load_dataset(sf)
    exp = client.post("/api/v1/research/experiments", json={**BODY, "name": "ui"}).json()
    assert client.get(f"/api/v1/research/experiments/{exp['id']}/runs").json() == []
    _problem(client.get(f"/api/v1/research/experiments/{uuid.uuid4()}/runs"), 404, "not-found")
    run = client.post(
        f"/api/v1/research/experiments/{exp['id']}/runs", json={"kind": "pilot"}
    ).json()
    runs = client.get(f"/api/v1/research/experiments/{exp['id']}/runs").json()
    assert [r["id"] for r in runs] == [run["id"]]

    prog = client.get(f"/api/v1/research/runs/{run['id']}").json()
    assert prog["config_id"] == exp["id"] and prog["dataset_id"] == run["dataset_id"]

    # no analysis yet: 404 problem, never computed on the fly
    _problem(client.get(f"/api/v1/research/runs/{run['id']}/analysis"), 404, "analysis-not-found")

    execute_run(
        sf,
        uuid.UUID(run["id"]),
        provider_factory=StubLlm(),
        ledger=DbLedgerWriter(sf),
        settings=RunnerSettings(sleep=lambda _s: None),
    )
    base = f"/api/v1/research/runs/{run['id']}/calls"
    page = client.get(f"{base}?limit=200").json()
    item = page["items"][0]
    for key in ("rendered_prompt_sha256", "latency_ms", "input_tokens", "output_tokens",
                "cost_usd", "attempts"):  # fmt: skip
        assert key in item, key
    assert len(item["rendered_prompt_sha256"]) == 64 and item["attempts"] == 1
    assert item["latency_ms"] == 1
    ru_s = client.get(f"{base}?limit=200&condition=RU_STANDARD").json()["items"]
    assert len(ru_s) == 15 and {c["condition"] for c in ru_s} == {"RU_STANDARD"}
    ok = client.get(f"{base}?limit=200&outcome=ok").json()["items"]
    assert ok and {c["outcome"] for c in ok} == {"ok"}
    _problem(client.get(f"{base}?condition=RU_S"), 422, "validation-error")
    _problem(client.get(f"{base}?outcome=great"), 422, "validation-error")

    score_run(sf, uuid.UUID(run["id"]))
    out = run_analysis(
        sf, uuid.UUID(run["id"]), out_dir=tmp_path / "an", bootstrap_resamples=100, pilot=True
    )
    r = client.get(f"/api/v1/research/runs/{run['id']}/analysis")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_pilot"] and body["label"].startswith("PILOT")
    assert sorted(body["variants"]) == ["ALL", "EXCL_INFRA"]
    assert {str(i) for i in out.analysis_run_ids} == set(body["analysis_run_ids"])
    exported = (tmp_path / "an" / "contrasts.csv").read_text("utf-8").splitlines()
    assert len(body["contrasts"]) == len(exported) - 1  # exactly the exported rows
    assert set(body["contrasts"][0]) == set(exported[0].split(","))
    assert {c["decision"] for c in body["contrasts"] if c["family"] == "primary"} == {
        "pilot_not_confirmatory"
    }
    # Downloads reuse persisted results only: no new runs, analyses or model attempts.
    import hashlib

    from sqlalchemy import func, select

    from qurylys.db.research_models import AnalysisRun, ExperimentRun, LlmCallLedger, ModelCall

    def persisted_counts() -> tuple[int, ...]:
        with sf() as session:
            return tuple(
                session.scalar(select(func.count()).select_from(model)) or 0
                for model in (ExperimentRun, AnalysisRun, ModelCall, LlmCallLedger)
            )

    before_download = persisted_counts()
    pin = body["analysis_run_ids"][0]
    export_base = f"/api/v1/research/runs/{run['id']}/exports"
    assert {"analysis.json", "manifest.json", "condition_accuracy.csv", "contrasts.csv"} <= set(
        body["exports"]
    )
    for name in body["exports"]:
        download = client.get(f"{export_base}/{name}?analysis_id={pin}")
        assert download.status_code == 200, download.text
        assert download.headers["content-disposition"] == (
            f'attachment; filename="qurylys-{run["id"]}-{name}"'
        )
        assert download.headers["etag"] == f'"{hashlib.sha256(download.content).hexdigest()}"'
        if name.endswith(".csv"):
            assert download.content == (tmp_path / "an" / name).read_bytes()
        elif name == "analysis.json":
            assert download.json()["condition_accuracy"] == body["condition_accuracy"]
            assert download.json()["contrasts"] == body["contrasts"]
            assert set(download.json()["analysis_run_ids"]) == set(body["analysis_run_ids"])
        else:
            assert "out_dir" not in download.json()
            assert (
                download.json()["files"]["contrasts.csv"]["sha256"]
                == hashlib.sha256((tmp_path / "an" / "contrasts.csv").read_bytes()).hexdigest()
            )
    assert persisted_counts() == before_download
    # A modified export is refused rather than served.
    (tmp_path / "an" / "condition_accuracy.csv").write_text("tampered\n", encoding="utf-8")
    for name in ("condition_accuracy.csv", "analysis.json"):
        _problem(
            client.get(f"{export_base}/{name}?analysis_id={pin}"),
            409,
            "analysis-export-unavailable",
        )
    assert persisted_counts() == before_download
    _problem(
        client.get(f"/api/v1/research/runs/{run['id']}/analysis"),
        409,
        "analysis-export-unavailable",
    )
