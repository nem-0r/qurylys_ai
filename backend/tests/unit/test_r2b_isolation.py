"""Round-2 review (#15 #16 #17 #19): process-group cleanup, worker watchdog, fork safety, TTL."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
import types
from pathlib import Path

import pytest

from qurylys.jobs import isolation
from qurylys.jobs.isolation import IsolationError, run_isolated


@pytest.fixture(autouse=True)
def clean_pool() -> None:
    isolation.shutdown_inspect_workers()
    yield  # type: ignore[misc]
    isolation.shutdown_inspect_workers()


def _dead(pid: int, within: float = 5.0) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


# ---- #15
@pytest.mark.parametrize("exit_code", [0, 3])
def test_r15_leader_exit_kills_leftover_process_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    pidfile = tmp_path / "pid"
    script = tmp_path / "fake_python"
    script.write_text(
        f"#!/bin/sh\nsleep 300 >/dev/null 2>&1 &\necho $! > {pidfile}\nexit {exit_code}\n"
    )
    script.chmod(0o755)
    monkeypatch.setattr(isolation, "sys", types.SimpleNamespace(executable=str(script)))
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(IsolationError):
        run_isolated("pipeline", pdf, memory_mb=256, cpu_s=5, wall_timeout_s=20, cancel_check=None)
    orphan = int(pidfile.read_text())
    try:
        assert _dead(orphan), "descendant of the pipeline leader survived the leader's exit"
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(orphan, signal.SIGKILL)


# ---- #16
_STALLED_WORKER = """
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("inspect_worker", {worker!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.inspect = lambda path: time.sleep(600)  # a parse that never returns
sys.argv = ["inspect_worker", "512"]
raise SystemExit(mod.main())
"""


def _stalled_worker_cmd(tmp_path: Path) -> list[str]:
    worker = Path(isolation.__file__).with_name("inspect_worker.py")
    script = tmp_path / "stalled_worker.py"
    script.write_text(_STALLED_WORKER.format(worker=str(worker)))
    return [sys.executable, "-I", str(script)]


def test_r16_worker_exits_when_parent_dies_during_stuck_task(tmp_path: Path) -> None:
    pidfile = tmp_path / "wpid"
    parent_code = textwrap.dedent(
        f"""
        import json, subprocess, time
        w = subprocess.Popen({_stalled_worker_cmd(tmp_path)!r},
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        open({str(pidfile)!r}, "w").write(str(w.pid))
        w.stdin.write((json.dumps({{"path": "x.pdf", "cpu_s": 30, "wall_s": 120}})
                       + "\\n").encode())
        w.stdin.flush()
        time.sleep(600)
        """
    )
    parent = subprocess.Popen([sys.executable, "-c", parent_code])
    try:
        end = time.monotonic() + 10
        while not pidfile.exists() and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(1.5)  # let the worker block inside the task
        wpid = int(pidfile.read_text())
        parent.kill()
        parent.wait()
        assert _dead(wpid, within=8.0), "worker outlived its dead parent despite wall_s=120"
    finally:
        parent.kill()


def test_r16_worker_enforces_task_wall_limit_itself(tmp_path: Path) -> None:
    w = subprocess.Popen(
        _stalled_worker_cmd(tmp_path),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        assert w.stdin is not None
        w.stdin.write(b'{"path": "x.pdf", "cpu_s": 30, "wall_s": 1}\n')
        w.stdin.flush()
        assert w.wait(timeout=10) != 0  # killed by its own alarm, parent still alive
    finally:
        w.kill()


# ---- #17
def test_r17_fork_while_pool_lock_is_held_leaves_child_a_usable_lock() -> None:
    holding = threading.Event()

    def hold() -> None:
        with isolation._pool_lock:
            holding.set()
            time.sleep(0.5)

    t = threading.Thread(target=hold)
    t.start()
    assert holding.wait(2)
    pid = os.fork()
    if pid == 0:  # child: must be able to take the pool lock and use the pool
        code = 1
        try:
            if isolation._pool_lock.acquire(timeout=1):
                isolation._pool_lock.release()
                code = 0
        finally:
            os._exit(code)
    t.join()
    _, status = os.waitpid(pid, 0)
    assert os.WEXITSTATUS(status) == 0


def test_r17_child_does_not_inherit_parent_idle_workers() -> None:
    w = isolation._Worker(512)
    isolation._release_worker(w)
    assert isolation._idle
    pid = os.fork()
    if pid == 0:
        os._exit(0 if not isolation._idle else 1)
    _, status = os.waitpid(pid, 0)
    assert os.WEXITSTATUS(status) == 0
    assert isolation._idle  # the parent keeps its own


# ---- #19
def test_r19_idle_worker_is_terminated_without_a_new_acquire(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(isolation, "IDLE_TTL_S", 0.4)
    w = isolation._Worker(512)
    isolation._release_worker(w)
    assert w.alive()
    end = time.monotonic() + 5
    while w.alive() and time.monotonic() < end:
        time.sleep(0.1)
    assert not w.alive()
    assert w not in isolation._idle


def test_r19_acquire_reaps_every_expired_idle_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "IDLE_TTL_S", 10_000.0)  # timer will not fire
    a, b = isolation._Worker(512), isolation._Worker(512)
    isolation._release_worker(a)
    isolation._release_worker(b)
    a.idle_since -= 20_000  # oldest, at the bottom of the stack
    got = isolation._acquire_worker(512)
    assert got is b
    assert not a.alive()
    isolation._release_worker(got)
