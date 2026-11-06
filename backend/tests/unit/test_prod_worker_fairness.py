"""Production queue isolation with two real solo workers and synthetic, model-free tasks."""

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import yaml
from celery import Celery

ROOT = Path(__file__).resolve().parents[3]


def _services() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "infra/docker-compose.prod.yml").read_text())["services"]


def _mib(value: str) -> int:
    return int(value[:-1]) * (1024 if value[-1].lower() == "g" else 1)


def test_production_consumers_and_16g_base_budget() -> None:
    services = _services()
    for role in ("control", "pipeline", "index", "research"):
        worker = services[f"worker-{role}"]
        command = worker["command"]
        queues = command[command.index("-Q") + 1]
        assert queues == ("pipeline,celery" if role == "pipeline" else role)
        assert "--pool=solo" in command
        assert f"worker:{role}@*" in worker["healthcheck"]["test"][-1]
    steady = {
        name: spec
        for name, spec in services.items()
        if not spec.get("profiles") and name != "migrate"
    }
    assert sum(_mib(spec["mem_limit"]) for spec in steady.values()) <= 13 * 1024


def test_index_task_completes_while_research_process_is_occupied(tmp_path: Path) -> None:
    """Filesystem broker only: actual Celery solo consumers, no Redis, DB, E5 or LLM calls."""
    services = _services()
    # Both broker ends share a directory, so independent processes exchange messages locally.
    broker = tmp_path / "broker"
    broker.mkdir()
    control = tmp_path / "control"
    control.mkdir()
    options = {
        "data_folder_in": str(broker),
        "data_folder_out": str(broker),
        "control_folder": str(control),
        "polling_interval": 0.1,
    }
    source = """import os, time
from pathlib import Path
from celery import Celery
app = Celery("queue-fairness", broker="filesystem://")
app.conf.update(broker_transport_options=OPTIONS, worker_prefetch_multiplier=1)
root = Path(os.environ["FAIRNESS_ROOT"])
@app.task(name="qurylys.research_run_batch")
def research():
    (root / "research_started").touch()
    until = time.monotonic() + 20
    while not (root / "release_research").exists() and time.monotonic() < until:
        time.sleep(0.05)
    (root / "research_finished").touch()
@app.task(name="qurylys.index_document")
def index():
    (root / "index_finished").touch()
""".replace("OPTIONS", repr(options))
    (tmp_path / "fairness_app.py").write_text(source)
    app = Celery("queue-fairness-producer", broker="filesystem://")
    app.conf.broker_transport_options = options
    processes: list[subprocess.Popen[bytes]] = []
    logs = []

    def wait_for(name: str) -> None:
        deadline = time.monotonic() + 15
        while not (tmp_path / name).exists():
            assert all(p.poll() is None for p in processes), "synthetic worker exited"
            assert time.monotonic() < deadline, f"timed out waiting for {name}"
            time.sleep(0.05)

    try:
        for role in ("index", "research"):
            configured = services[f"worker-{role}"]["command"]
            queue = configured[configured.index("-Q") + 1]
            log = (tmp_path / f"{role}.log").open("wb")
            logs.append(log)
            processes.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "celery",
                        "-A",
                        "fairness_app:app",
                        "worker",
                        "--pool=solo",
                        "-Q",
                        queue,
                        "-n",
                        f"fairness-{role}@%h",
                        "--without-mingle",
                        "--without-gossip",
                        "--without-heartbeat",
                        "--loglevel=ERROR",
                    ],
                    cwd=tmp_path,
                    env={**os.environ, "FAIRNESS_ROOT": str(tmp_path)},
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            )
        app.send_task("qurylys.research_run_batch", queue="research")
        wait_for("research_started")
        app.send_task("qurylys.index_document", queue="index")
        wait_for("index_finished")
        assert not (tmp_path / "research_finished").exists()
        (tmp_path / "release_research").touch()
        wait_for("research_finished")
    finally:
        (tmp_path / "release_research").touch()
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for log in logs:
            log.close()
        app.close()
