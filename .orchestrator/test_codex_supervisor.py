"""Real subprocess checks; the fake executable never calls a model or network."""

import contextlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

SOURCE = Path(__file__).with_name("codex_supervisor.py")
SID = "11111111-1111-4111-8111-111111111111"


def harness(tmp_path, mode="limit"):
    control = tmp_path / ".orchestrator"
    control.mkdir()
    runner = control / SOURCE.name
    shutil.copy2(SOURCE, runner)
    task = tmp_path / "task.md"
    task.write_text("Synthetic local task")
    fake = tmp_path / "fake-codex"
    fake.write_text(f'''#!{sys.executable}
import json,os,pathlib,sys,time
root=pathlib.Path(__file__).parent
(root/'child.pid').write_text(str(os.getpid()))
calls=root/'calls.json'
rows=json.loads(calls.read_text()) if calls.exists() else []
rows.append(sys.argv[1:]);calls.write_text(json.dumps(rows))
print(json.dumps({{"type":"thread.started","thread_id":"{SID}"}}),flush=True)
mode=os.environ['FAKE_MODE']
if mode=='quiet':time.sleep(30)
if mode=='delayed_limit' and len(rows)==1:time.sleep(2)
if mode=='tool':
 print(json.dumps({{"type":"item.completed","item":{{"output":"usage limit 429"}}}}))
 sys.exit(2)
if len(rows)==1:
 if mode=='model':
  print(json.dumps({{"type":"error","message":"Model is unavailable"}}));sys.exit(1)
 print(json.dumps({{"type":"error","message":"You have hit your usage limit"}}));sys.exit(1)
print(json.dumps({{"type":"turn.completed"}}))
''')
    fake.chmod(0o700)
    env = {**os.environ, "CODEX_BIN": str(fake), "FAKE_MODE": mode}
    for key in (
        "CODEX_RETRY_WAIT",
        "CODEX_MAX_HOURS",
        "CODEX_MAX_ITERS",
        "CODEX_MODEL",
        "CODEX_EFFORT",
        "CODEX_FALLBACK_MODELS",
    ):
        env.pop(key, None)
    log = tmp_path / "run.log"
    return [sys.executable, str(runner), str(task), str(log)], env, log


def state_when_saved(log, process, *, retry=False):
    state = log.with_suffix(".log.state.json")
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if state.exists():
            saved = json.loads(state.read_text())
            if not retry or "retry_at" in saved:
                return saved
        if process.poll() is not None:
            raise AssertionError(log.read_text())
        time.sleep(0.02)
    raise AssertionError("No saved checkpoint")


def test_same_thread_resumes_once_after_real_limit(tmp_path):
    command, env, log = harness(tmp_path)
    env["CODEX_RETRY_WAIT"] = "1"
    result = subprocess.run(
        command, check=False, env=env, capture_output=True, timeout=12
    )
    assert result.returncode == 0, result.stderr
    calls = json.loads((tmp_path / "calls.json").read_text())
    assert len(calls) == 2
    assert calls[1][:3] == ["exec", "resume", SID]
    assert "resume after 1s" in log.read_text()


def test_unavailable_model_falls_back_on_saved_thread(tmp_path):
    command, env, log = harness(tmp_path, "model")
    result = subprocess.run(
        command, check=False, env=env, capture_output=True, timeout=8
    )
    assert result.returncode == 0, result.stderr
    calls = json.loads((tmp_path / "calls.json").read_text())
    assert len(calls) == 2
    assert calls[1][:3] == ["exec", "resume", SID]
    assert calls[1][calls[1].index("-m") + 1] == "gpt-6.1-terra"
    assert "switching to gpt-6.1-terra" in log.read_text()


def test_five_hour_delay_is_persisted_and_stop_is_interruptible(tmp_path):
    command, env, log = harness(tmp_path)
    process = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL)
    try:
        state = state_when_saved(log, process, retry=True)
        assert 17990 < state["retry_at"] - time.time() <= 18000
        assert state["session"] == SID
        (tmp_path / ".orchestrator/CODEX_STOP").touch()
        assert process.wait(timeout=4) == 130
        assert len(json.loads((tmp_path / "calls.json").read_text())) == 1
        # Simulate the scheduled retry becoming due after supervisor restart.
        saved = log.with_suffix(".log.state.json")
        state["retry_at"] = time.time() - 1
        saved.write_text(json.dumps(state))
        (tmp_path / ".orchestrator/CODEX_STOP").unlink()
        resumed = subprocess.run(
            command, check=False, env=env, capture_output=True, timeout=5
        )
        assert resumed.returncode == 0
        assert json.loads((tmp_path / "calls.json").read_text())[1][:3] == [
            "exec",
            "resume",
            SID,
        ]
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=4)


def test_tool_output_is_not_a_model_limit(tmp_path):
    command, env, log = harness(tmp_path, "tool")
    result = subprocess.run(
        command, check=False, env=env, capture_output=True, timeout=5
    )
    assert result.returncode == 2
    assert len(json.loads((tmp_path / "calls.json").read_text())) == 1
    assert "Account limit" not in log.read_text()


def test_single_writer_lock_and_quiet_process_not_restarted(tmp_path):
    command, env, _log = harness(tmp_path, "quiet")
    process = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 5
        while not (tmp_path / "calls.json").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        second = subprocess.run(
            command, check=False, env=env, capture_output=True, timeout=4
        )
        assert second.returncode == 73
        assert process.poll() is None
        assert len(json.loads((tmp_path / "calls.json").read_text())) == 1
        (tmp_path / ".orchestrator/CODEX_STOP").touch()
        assert process.wait(timeout=5) == 130
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


def test_events_ignore_unrelated_errors_and_invalid_ids():
    spec = importlib.util.spec_from_file_location("supervisor", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.events('{"type":"thread.started","thread_id":"not-a-uuid"}') == (
        None,
        False,
    )
    assert module.events(
        '{"type":"turn.failed","error":{"message":"context window exceeded"}}'
    ) == (None, False)
    assert module.events(
        '{"type":"turn.failed","error":{"message":"rate_limit_exceeded"}}'
    ) == (
        None,
        True,
    )


def test_child_keeps_writer_lock_if_supervisor_is_killed(tmp_path):
    command, env, _log = harness(tmp_path, "quiet")
    process = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL)
    child = None
    try:
        deadline = time.monotonic() + 5
        while not (tmp_path / "calls.json").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        child = int((tmp_path / "child.pid").read_text())
        process.kill()
        process.wait(timeout=3)
        replacement = subprocess.run(
            command, check=False, env=env, capture_output=True, timeout=3
        )
        assert replacement.returncode == 73
        assert len(json.loads((tmp_path / "calls.json").read_text())) == 1
    finally:
        if child is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child, signal.SIGTERM)
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=4)


def test_restart_resets_model_index_when_chain_changes(tmp_path):
    command, env, log = harness(tmp_path, "model")
    env["CODEX_MODEL"] = "preferred-new"
    saved = log.with_suffix(".log.state.json")
    saved.write_text(
        json.dumps(
            {
                "session": SID,
                "model_index": 1,
                "models": ["preferred-old", "gpt-6.1-terra", "gpt-6-astra"],
            }
        )
    )
    result = subprocess.run(
        command, check=False, env=env, capture_output=True, timeout=8
    )
    assert result.returncode == 0, result.stderr
    calls = json.loads((tmp_path / "calls.json").read_text())
    assert calls[0][calls[0].index("-m") + 1] == "preferred-new"
    assert calls[1][calls[1].index("-m") + 1] == "gpt-6.1-terra"


def test_killed_parent_recovers_delayed_child_limit_before_restart(tmp_path):
    command, env, log = harness(tmp_path, "delayed_limit")
    process = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL)
    try:
        state_when_saved(log, process)
        deadline = time.monotonic() + 5
        while not (tmp_path / "calls.json").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        process.kill()
        process.wait(timeout=3)
        # Wait for the orphan's actual limit output and release of inherited lock.
        deadline = time.monotonic() + 6
        while "usage limit" not in log.read_text() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert "usage limit" in log.read_text()
        time.sleep(0.1)
        replacement = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL)
        try:
            saved = log.with_suffix(".log.state.json")
            deadline = time.monotonic() + 4
            state = json.loads(saved.read_text())
            while "retry_at" not in state and time.monotonic() < deadline:
                time.sleep(0.02)
                state = json.loads(saved.read_text())
            assert state["session"] == SID
            assert 17990 < state["retry_at"] - time.time() <= 18000
            assert "attempt_offset" not in state
            assert len(json.loads((tmp_path / "calls.json").read_text())) == 1
            (tmp_path / ".orchestrator/CODEX_STOP").touch()
            assert replacement.wait(timeout=4) == 130
            state["retry_at"] = time.time() - 1
            saved.write_text(json.dumps(state))
            (tmp_path / ".orchestrator/CODEX_STOP").unlink()
            result = subprocess.run(
                command, check=False, env=env, capture_output=True, timeout=5
            )
            assert result.returncode == 0, result.stderr
            assert json.loads((tmp_path / "calls.json").read_text())[1][:3] == [
                "exec",
                "resume",
                SID,
            ]
        finally:
            if replacement.poll() is None:
                replacement.terminate()
                replacement.wait(timeout=4)
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=4)
