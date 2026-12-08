"""CLI freeze records config lineage (`derived_from`, audit 6a-12)."""

import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker
from test_research_e2e import cli, sf  # noqa: F401 - fixture

from qurylys.db.research_models import ExperimentConfig
from qurylys.research.cli import main

pytestmark = pytest.mark.integration


def _cfg(tmp_path: Path, name: str, **extra: object) -> str:
    path = tmp_path / f"{name}.json"
    spec = {"name": name, "provider": "mock", "model_id": "mock-1", **extra}
    path.write_text(json.dumps(spec), encoding="utf-8")
    return str(path)


def test_freeze_records_derived_from(
    sf: sessionmaker[Session],  # noqa: F811
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    pilot_id = cli(capsys, sf, "freeze", _cfg(tmp_path, "pilot-cfg"))["config_id"]
    final_id = cli(capsys, sf, "freeze", _cfg(tmp_path, "final-cfg", derived_from=pilot_id))[
        "config_id"
    ]
    with sf() as s:
        final = s.get(ExperimentConfig, final_id)
        assert final is not None and str(final.derived_from_id) == pilot_id

    # the same name again with a different lineage is refused, not silently reused
    other = cli(capsys, sf, "freeze", _cfg(tmp_path, "other-cfg"))["config_id"]
    clash = _cfg(tmp_path, "final-cfg", derived_from=other)
    assert main(["freeze", clash], session_factory=sf) == 2
    assert "already exists with derived_from" in capsys.readouterr().err


def test_freeze_refuses_bad_or_unknown_derived_from(
    sf: sessionmaker[Session],  # noqa: F811
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    assert main(["freeze", _cfg(tmp_path, "a", derived_from="nope")], session_factory=sf) == 2
    assert "derived_from must be a UUID" in capsys.readouterr().err
    unknown = "00000000-0000-4000-8000-000000000000"
    assert main(["freeze", _cfg(tmp_path, "b", derived_from=unknown)], session_factory=sf) == 1
    assert "derived_from config not found" in capsys.readouterr().err
    with sf() as s:
        assert s.query(ExperimentConfig).filter(ExperimentConfig.name == "b").count() == 0
