"""Exercise the CI install script with a fake installer; never download wheels."""

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("cpu_exit", [0, 1])
def test_ci_torch_install_uses_lock_and_fails_without_exact_cpu_build(
    tmp_path: Path, cpu_exit: int
) -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    install = workflow.split("- name: Install dependencies (CPU torch, no model download)\n", 1)[1]
    install = install.split("        run: |\n", 1)[1].split("\n      - name:", 1)[0]
    script = "\n".join(line.removeprefix("          ") for line in install.splitlines())
    calls = tmp_path / "calls.jsonl"
    fake_uv = tmp_path / "uv"
    fake_uv.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "with open(os.environ['CI_INSTALL_CALLS'], 'a') as out:\n"
        "    out.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "sys.exit(int(os.environ['CI_CPU_EXIT']) if sys.argv[1:3] == ['pip', 'install'] else 0)\n"
    )
    fake_uv.chmod(0o700)
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        cwd=ROOT / "backend",
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{Path(sys.executable).parent}:{os.environ['PATH']}",
            "CI_INSTALL_CALLS": str(calls),
            "CI_CPU_EXIT": str(cpu_exit),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == cpu_exit, result.stderr
    recorded = [json.loads(line) for line in calls.read_text().splitlines()]
    with (ROOT / "backend/uv.lock").open("rb") as lock:
        version = next(p["version"] for p in tomllib.load(lock)["package"] if p["name"] == "torch")
    assert len(recorded) == 2  # failed CPU install must not attempt another source/version
    assert recorded[0][:2] == ["sync", "--frozen"]
    assert recorded[1] == [
        "pip",
        "install",
        "--no-deps",
        f"torch=={version}",
        "--index-url",
        "https://download.pytorch.org/whl/cpu",
    ]
