#!/usr/bin/env python3
"""Single-writer Codex task runner; account limits resume after five hours.

No output watchdog: only an actual exit ends a run. Documented JSON events
identify its thread and errors; tool-output mentions of HTTP429 are ignored.
"""

import argparse
import contextlib
import fcntl
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONTROL = REPO / ".orchestrator"
LIMIT = re.compile(
    r"usage.limit|rate.limit|rate_limit|too many requests|try again (?:at|in)",
    re.IGNORECASE,
)
UUID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.IGNORECASE)
MODEL_FAILURE = re.compile(
    r"model.{0,100}(?:unavailable|not available|not found|not supported|does not exist)"
    r"|unsupported model|no access to.{0,40}model",
    re.IGNORECASE,
)


def model_unavailable(output):
    for line in output.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            if MODEL_FAILURE.search(line):
                return True
            continue
        if (
            isinstance(item, dict)
            and item.get("type") in {"error", "turn.failed"}
            and MODEL_FAILURE.search(json.dumps(item))
        ):
            return True
    return False


def events(output):
    session, limited = None, False
    for line in output.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            limited |= bool(LIMIT.search(line))
            continue
        if not isinstance(item, dict):
            continue
        if item.get("type") == "thread.started" and UUID.fullmatch(
            str(item.get("thread_id", ""))
        ):
            session = item["thread_id"]
        if item.get("type") in {"error", "turn.failed"}:
            limited |= bool(LIMIT.search(json.dumps(item)))
    return session, limited


def persist(path, state):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n")
    os.replace(temporary, path)


def run(args):
    os.umask(0o077)
    task, log = args.task.resolve(), args.log.resolve()
    if not task.is_file():
        raise ValueError("Task file missing")
    delay = int(os.environ.get("CODEX_RETRY_WAIT", "18000"))
    max_hours = float(os.environ.get("CODEX_MAX_HOURS", "0"))
    max_iters = int(os.environ.get("CODEX_MAX_ITERS", "0"))
    if delay <= 0 or max_hours < 0 or max_iters < 0:
        raise ValueError("Positive retry delay required; limits use 0 for unlimited")
    log.parent.mkdir(parents=True, exist_ok=True)
    state_path = log.with_suffix(log.suffix + ".state.json")
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if state.get("task") not in (None, str(task)):
        raise ValueError("Saved state belongs to another task")
    state["task"] = str(task)
    models = list(
        dict.fromkeys(
            [os.environ.get("CODEX_MODEL")]
            + [
                value.strip()
                for value in os.environ.get(
                    "CODEX_FALLBACK_MODELS", "gpt-6.1-terra,gpt-6-astra"
                ).split(",")
                if value.strip()
            ]
        )
    )
    model_index = (
        int(state.get("model_index", 0)) if state.get("models") == models else 0
    )
    state["models"] = models
    if not 0 <= model_index < len(models):
        model_index = 0
    if state.get("session") and not UUID.fullmatch(state["session"]):
        raise ValueError("Invalid saved thread id")
    started, interrupted = time.time(), False

    def interrupt(_signal, _frame):
        nonlocal interrupted
        interrupted = True

    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)

    def stopped():
        return interrupted or (CONTROL / "CODEX_STOP").exists()

    def note(message):
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}"
        with log.open("a") as stream:
            stream.write(line + "\n")
        print(line, flush=True)

    with (CONTROL / "codex_supervisor.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            note("Workspace already owned by another supervisor")
            return 73
        lock.seek(0)
        lock.truncate()
        lock.write(str(os.getpid()))
        lock.flush()
        # The child inherits the lock. Once we acquire it, an unfinished attempt
        # cannot still be writing; recover its output before launching anything.
        if "attempt_offset" in state:
            with log.open("rb") as output:
                output.seek(state["attempt_offset"])
                recovered = output.read().decode(errors="replace")
            sid, limited = events(recovered)
            state["session"] = sid or state.get("session")
            state.pop("attempt_offset")
            if limited:
                # Last write is at or after the limit event: never shorten its
                # five-hour wait, even when the parent died before parsing it.
                state["retry_at"] = log.stat().st_mtime + delay
            elif model_unavailable(recovered):
                model_index = (model_index + 1) % len(models)
                state["model_index"] = model_index
                if model_index == 0:
                    state["retry_at"] = log.stat().st_mtime + delay
            else:
                state["last_exit"] = "unknown_after_supervisor_crash"
                persist(state_path, state)
                note(
                    "Interrupted attempt has no recoverable limit/model failure; inspect log"
                )
                return 70
            persist(state_path, state)
        while not stopped():
            if args.cycle and (CONTROL / "codex_reports/GOAL_DONE").exists():
                return 0
            if args.cycle and (CONTROL / "NEEDS_OWNER").exists():
                note("Owner input required; goal not declared complete")
                return 77
            if max_hours and time.time() - started >= max_hours * 3600:
                return 75
            retry_at = float(state.get("retry_at", 0))
            if retry_at > time.time():
                time.sleep(min(1, max(0, retry_at - time.time())))
                continue
            iteration = int(state.get("iterations", 0))
            if max_iters and iteration >= max_iters:
                return 75
            command = [os.environ.get("CODEX_BIN", "codex"), "exec"]
            session = state.get("session")
            if session:
                command += ["resume", session]
            command += [
                "--json",
                "--skip-git-repo-check",
                "-c",
                'approval_policy="never"',
                "-c",
                "sandbox_workspace_write.network_access=true",
            ]
            if models[model_index]:
                command += ["-m", models[model_index]]
            if os.environ.get("CODEX_EFFORT"):
                command += [
                    "-c",
                    f"model_reasoning_effort={os.environ['CODEX_EFFORT']}",
                ]
            command += (
                [
                    (
                        f"Continue where you stopped. Reread {task} and the current checkpoint; "
                        "do not redo completed work; honor latest owner authorizations."
                    )
                ]
                if session
                else ["-C", str(REPO), "-s", args.sandbox, "-"]
            )
            note(
                f"Starting {'resume' if session else 'task'} iteration {iteration + 1}"
            )
            offset = log.stat().st_size
            state.update(attempt_offset=offset, model_index=model_index)
            persist(state_path, state)
            with task.open("rb") as input_stream, log.open("ab", buffering=0) as output:
                process = subprocess.Popen(
                    command,
                    cwd=REPO,
                    stdin=input_stream,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    pass_fds=(lock.fileno(),),
                )
                stall_s = float(os.environ.get("CODEX_STALL_S", "2700"))
                last_size, last_change, stalled = log.stat().st_size, time.time(), False
                while process.poll() is None:
                    size = log.stat().st_size
                    if size != last_size:
                        last_size, last_change = size, time.time()
                    elif time.time() - last_change > stall_s:
                        # No output for too long (e.g. laptop sleep, hung tool): kill and
                        # resume the same session instead of ending the whole loop.
                        stalled = True
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(process.pid, signal.SIGTERM)
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            os.killpg(process.pid, signal.SIGKILL)
                            process.wait()
                        break
                    if stopped():
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(process.pid, signal.SIGTERM)
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            os.killpg(process.pid, signal.SIGKILL)
                            process.wait()
                        break
                    time.sleep(1)
                rc = process.wait()
            with log.open("rb") as output:
                output.seek(offset)
                attempt_output = output.read().decode(errors="replace")
                sid, limited = events(attempt_output)
            state.update(session=sid or session, last_exit=rc)
            state.pop("attempt_offset", None)
            if stopped():
                persist(state_path, state)
                return 130
            if stalled:
                persist(state_path, state)
                note(f"Stalled: no output for {stall_s:.0f}s; resuming the same session")
                continue
            if rc and limited:
                state["retry_at"] = time.time() + delay
                persist(state_path, state)
                note(f"Account limit: checkpoint saved; resume after {delay}s")
                continue
            if rc and model_unavailable(attempt_output):
                model_index += 1
                if model_index >= len(models):
                    model_index = 0
                    state["retry_at"] = time.time() + delay
                    note(f"Model choices unavailable; retry after {delay}s")
                else:
                    note(f"Model unavailable; switching to {models[model_index]}")
                state["model_index"] = model_index
                persist(state_path, state)
                continue
            state.update(retry_at=0, iterations=iteration + 1)
            if rc == 0:
                state["session"] = None
            persist(state_path, state)
            if rc or not args.cycle:
                return rc
        note("Stopped by owner; state retained")
        return 130


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path)
    parser.add_argument("log", type=Path)
    parser.add_argument("sandbox", nargs="?", default="workspace-write")
    parser.add_argument("--cycle", action="store_true")
    raise SystemExit(run(parser.parse_args()))
