"""Explicit synthetic-only setup/execution for the web HTTP smoke. No freeze or network LLM.

Run with backend/.venv/bin/python -B from backend/; every file stays under web/.smoke.
Only the fresh run recorded in this smoke's context may be executed/scored/analysed.
"""
import json
import shutil
import sys
import uuid
from pathlib import Path

from qurylys.db.research_models import ExperimentConfig, ExperimentRun, ResearchDataset
from qurylys.db.session import SessionLocal
from qurylys.research.analysis import run_analysis
from qurylys.research.dataset import import_dataset, validate_dataset
from qurylys.research.ledger import DbLedgerWriter
from qurylys.research.providers import default_factory
from qurylys.research.runner import execute_run
from qurylys.research.scoring_stage import score_run

ROOT = Path(__file__).resolve().parents[2]
mode, directory = sys.argv[1], Path(sys.argv[2]).resolve()
assert directory.is_relative_to(ROOT / "web" / ".smoke")
directory.mkdir(parents=True, exist_ok=True)
context_path = directory / "context.json"

if mode == "prepare":
    assert not context_path.exists()
    fixture = ROOT / "backend/tests/fixtures/research/synthetic_pilot_v1"
    target = directory / "dataset"
    shutil.copytree(fixture, target)
    manifest_path = target / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert manifest["kind"] == "pilot"
    assert all(sample["origin"] == "synthetic" for sample in manifest["samples"])
    manifest["name"] = "web-research-smoke-" + directory.name
    manifest["hosted_use_permitted"] = False
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False))
    with SessionLocal.begin() as session:
        dataset = import_dataset(session, target)
        validation = validate_dataset(session, dataset.id)
        assert validation.ok, validation
        context = {"dataset_id": str(dataset.id), "dataset_name": dataset.name}
    context_path.write_text(json.dumps(context))
    print(json.dumps(context))
elif mode == "execute":
    context = json.loads(context_path.read_text())
    run_id = uuid.UUID(sys.argv[3])
    config_id = uuid.UUID(sys.argv[4])
    with SessionLocal() as session:
        run = session.get(ExperimentRun, run_id)
        config = session.get(ExperimentConfig, config_id)
        dataset = session.get(ResearchDataset, uuid.UUID(context["dataset_id"]))
        assert run and config and dataset
        assert str(run.dataset_id) == context["dataset_id"] and run.config_id == config.id
        assert config.name == context["dataset_name"] and run.kind == "pilot"
        assert config.provider == "mock" and not config.is_hosted and not config.hosted_opt_in
        assert config.status == "draft" and config.frozen_at is None
        assert dataset.name == context["dataset_name"] and not dataset.hosted_use_permitted
        assert run.status == "planned" and not context.get("executed")
    # Production offline provider deliberately answers with empty records, not gold answers.
    result = execute_run(SessionLocal, run_id, provider_factory=default_factory(SessionLocal)(config_id), ledger=DbLedgerWriter(SessionLocal))
    assert result.status == "completed", result
    score_run(SessionLocal, run_id)
    analysis = run_analysis(SessionLocal, run_id, out_dir=directory / "exports", pilot=True)
    context.update({"run_id": str(run_id), "config_id": str(config_id), "executed": True,
                    "analysis_run_ids": [str(value) for value in analysis.analysis_run_ids],
                    "warnings": list(analysis.warnings), "is_pilot": analysis.is_pilot})
    context_path.write_text(json.dumps(context))
    print(json.dumps(context))
else:
    raise ValueError(mode)
