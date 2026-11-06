"""One isolated-DB, empty-prediction synthetic research demo; no local/hosted model I/O."""

import importlib.util
import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from qurylys.db.research_models import ExperimentConfig, ModelCall, ResearchDataset
from qurylys.research import providers

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo.py"
spec = importlib.util.spec_from_file_location("qurylys_synthetic_demo", SCRIPT)
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)
pytestmark = pytest.mark.integration


def test_offline_empty_pilot_persists_scores_exports_without_freezing_or_model_io(
    session_factory, tmp_path, monkeypatch
):
    def reject_provider(*_args, **_kwargs):
        pytest.fail("Research demo must never build a local or hosted model provider")

    monkeypatch.setattr(providers, "build_provider", reject_provider)
    namespace, directory = demo.new_artifacts(tmp_path)
    result = demo.research_demo(session_factory, namespace, directory)
    assert result["planned_calls"] == result["terminal_calls"] == 90
    assert result["correct_units"] == 0 and result["cost_usd"] == "0"
    assert result["is_pilot"] and not result["confirmatory"]
    manifest = json.loads((directory / "research-export" / "manifest.json").read_text())
    assert manifest["label"] == "PILOT - not confirmatory"
    assert (directory / "research-export" / "field_scores.csv").is_file()
    with session_factory() as session:
        configs = list(
            session.scalars(select(ExperimentConfig).where(ExperimentConfig.name == namespace))
        )
        datasets = list(
            session.scalars(select(ResearchDataset).where(ResearchDataset.name == namespace))
        )
        calls = list(
            session.scalars(
                select(ModelCall).where(ModelCall.experiment_run_id == uuid.UUID(result["run_id"]))
            )
        )
        assert len(configs) == len(datasets) == 1
        assert configs[0].status == "draft" and datasets[0].frozen_at is None
        assert len(calls) == 90 and all(call.status == "terminal" for call in calls)
        assert {json.dumps(json.loads(call.raw_text)) for call in calls} <= {"{}", '{"lines": []}'}
