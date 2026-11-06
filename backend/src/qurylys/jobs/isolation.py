"""Run untrusted-PDF parsing in a supervised child process (findings #7/#9).

Why: PyMuPDF is native code. One crafted stream can eat all memory or spin forever inside a
single C call that no between-pages deadline can interrupt, and the Celery `solo` pool does not
enforce `task_time_limit`. The child gets
  * RLIMIT_AS   (address space; enforced on Linux, NOT enforced by the macOS kernel),
  * RLIMIT_CPU  (SIGXCPU; enforced on both),
  * a wall-clock timeout enforced by the parent (kill of the whole process group),
  * a cancel poll (parent kills the child when the job is cancelled).
The result travels back as JSON through a private temp file. Never pickle: the child just
parsed hostile input, so the parent must not deserialize arbitrary objects from it. Only the
dataclasses of the allowlist below are rebuilt.

Upload inspection ("inspect") reuses a small pool of long-lived workers (inspect_worker.py,
stdlib + PyMuPDF only) instead of paying interpreter + import cost per upload. Reuse trade-off:
state could leak between two tasks of one worker (a PyMuPDF/MuPDF heap corrupted by a hostile
file, or a memory leak). Mitigations: every limit is still enforced per task (wall timeout
by the parent with SIGKILL of the process group, CPU budget re-armed per task, RLIMIT_AS on
Linux); a worker is discarded after ANY error, timeout, cancel, crash, malformed reply or
oversized reply, and after MAX_TASKS_PER_WORKER successful tasks; the worker never sees anything
but a path and returns only two scalars; the parent only accepts a strict {bool, int} reply. A
hostile file that corrupts the heap without crashing can still influence the NEXT inspection of
the same worker (e.g. a wrong page count); the pipeline job itself (the real parser) keeps a
fresh child per run and re-opens the file there. Full pipeline runs are NOT pooled.

Disable with QURYLYS_PIPELINE_ISOLATION=false (falls back to in-process, e.g. debugging).
"""

from __future__ import annotations

import atexit
import contextlib
import dataclasses
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import structlog

from qurylys.core.config import Settings, get_settings
from qurylys.document_processing.cancel import PipelineCancelled, current_cancel_check
from qurylys.jobs.runner import (
    PermanentPipelineError,
    PipelineError,
    PipelineOutput,
    TransientPipelineError,
)

log = structlog.get_logger()

MAX_RESULT_BYTES = 256 * 1024 * 1024
POLL_S = 0.25
MAX_TASKS_PER_WORKER = int(os.environ.get("QURYLYS_INSPECT_WORKER_MAX_TASKS", "50"))
MAX_IDLE_WORKERS = 2
IDLE_TTL_S = 120.0
MAX_REPLY_BYTES = 4096
_WORKER_SCRIPT = Path(__file__).with_name("inspect_worker.py")


class IsolationError(Exception):
    """The child exceeded a limit or died. `kind`: timeout | cpu | memory | crashed | no_result."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


_SAFE_REASON = re.compile(r"^[a-z0-9_]{1,40}(:[a-z0-9_]{1,40}){0,2}$")
_SAFE_TYPE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


class ChildException(RuntimeError):
    """An unexpected exception inside the isolated child. Carries only the exception class name
    and an optional stable reason code, never the message (it may embed document text)."""

    def __init__(self, error_type: object, reason: object = None) -> None:
        self.error_type = (
            error_type
            if isinstance(error_type, str) and _SAFE_TYPE.fullmatch(error_type)
            else "unknown"
        )
        self.reason = reason if isinstance(reason, str) and _SAFE_REASON.fullmatch(reason) else None
        suffix = f":{self.reason}" if self.reason else ""
        super().__init__(f"child_exception:{self.error_type}{suffix}")


# --------------------------------------------------------------------------- JSON codec

_TAG = "__t"


def _dataclass_registry() -> dict[str, type]:
    from qurylys.extraction.rules import boq
    from qurylys.jobs import runner

    reg: dict[str, type] = {}
    for module in (runner, boq):
        for name, obj in vars(module).items():
            if (
                isinstance(obj, type)
                and dataclasses.is_dataclass(obj)
                and obj.__module__ == module.__name__
            ):
                reg[name] = obj
    return reg


def encode(obj: Any) -> Any:
    if obj is None or isinstance(obj, bool | int | float | str):
        return obj
    if isinstance(obj, Decimal):
        return {_TAG: "dec", "v": str(obj)}
    if isinstance(obj, date):
        return {_TAG: "date", "v": obj.isoformat()}
    if isinstance(obj, tuple):
        return {_TAG: "tuple", "v": [encode(x) for x in obj]}
    if isinstance(obj, list):
        return [encode(x) for x in obj]
    if isinstance(obj, dict):
        return {_TAG: "dict", "v": [[encode(k), encode(v)] for k, v in obj.items()]}
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {
            _TAG: "dc",
            "n": type(obj).__name__,
            "v": {f.name: encode(getattr(obj, f.name)) for f in dataclasses.fields(obj)},
        }
    raise TypeError(f"cannot encode {type(obj).__name__}")


def decode(obj: Any, registry: dict[str, type] | None = None) -> Any:
    registry = registry if registry is not None else _dataclass_registry()
    if isinstance(obj, list):
        return [decode(x, registry) for x in obj]
    if not isinstance(obj, dict):
        return obj
    tag = obj.get(_TAG)
    if tag == "dec":
        return Decimal(obj["v"])
    if tag == "date":
        return date.fromisoformat(obj["v"])
    if tag == "tuple":
        return tuple(decode(x, registry) for x in obj["v"])
    if tag == "dict":
        return {decode(k, registry): decode(v, registry) for k, v in obj["v"]}
    if tag == "dc":
        cls = registry.get(obj["n"])
        if cls is None:
            raise ValueError(f"dataclass {obj['n']!r} is not allowed")
        return cls(**{k: decode(v, registry) for k, v in obj["v"].items()})
    raise ValueError("unknown encoded value")


# --------------------------------------------------------------------------- child side


def _apply_limits(memory_mb: int, cpu_s: int) -> None:
    """Best effort: a limit the OS refuses is skipped (macOS), the wall timeout still applies."""
    import resource

    plan = [
        (resource.RLIMIT_CPU, cpu_s, cpu_s + 5),
        (resource.RLIMIT_AS, memory_mb * 1024 * 1024, None),
    ]
    for which, soft, hard in plan:
        try:
            _, cur_hard = resource.getrlimit(which)
            hard_new = hard if hard is not None else soft
            if cur_hard != resource.RLIM_INFINITY:
                hard_new = min(hard_new, cur_hard)
                soft = min(soft, hard_new)
            resource.setrlimit(which, (soft, hard_new))
        except (ValueError, OSError):
            continue


def _target_pipeline(path: str, methods: tuple[str, ...] = ("rule",)) -> Any:
    from qurylys.jobs.pymupdf_runner import PymupdfPipelineRunner

    return PymupdfPipelineRunner().run(Path(path), methods=methods)


def _target_inspect(path: str, methods: tuple[str, ...] = ("rule",)) -> Any:
    from qurylys.documents.inspect import inspect_pdf

    return inspect_pdf(path)


def _target_page_texts(path: str, methods: tuple[str, ...] = ("rule",)) -> Any:
    from qurylys.retrieval.page_text import pdf_page_texts_covered

    return pdf_page_texts_covered(path, ocr="ocr" in methods).to_wire()


def _target_package_text(path: str, methods: tuple[str, ...] = ("rule",)) -> Any:
    from qurylys.document_processing.title_page import first_page_blocks

    return first_page_blocks(path)


def _target_presence(path: str, methods: tuple[str, ...] = ("rule",)) -> Any:
    from qurylys.document_processing.presence import detect_presence

    return detect_presence(path)


TARGETS: dict[str, Callable[[str, tuple[str, ...]], Any]] = {
    "pipeline": _target_pipeline,
    "inspect": _target_inspect,
    "page_texts": _target_page_texts,
    "package_text": _target_package_text,
    "presence": _target_presence,
}


def _child_main(argv: list[str]) -> int:
    target, path, out_path, mem_mb, cpu_s = argv[0], argv[1], argv[2], int(argv[3]), int(argv[4])
    methods = tuple(m for m in argv[5].split(",") if m) if len(argv) > 5 else ("rule",)
    _apply_limits(mem_mb, cpu_s)
    payload: dict[str, Any]
    try:
        payload = {"ok": encode(TARGETS[target](path, methods))}
    except MemoryError:
        payload = {"err": {"kind": "memory", "message": "memory limit exceeded"}}
    except PipelineError as exc:
        payload = {
            "err": {
                "kind": "pipeline",
                "transient": isinstance(exc, TransientPipelineError),
                "category": exc.category,
                "message": exc.message,
            }
        }
    except Exception as exc:
        err: dict[str, Any] = {"kind": "exception", "type": type(exc).__name__}
        reason = getattr(exc, "reason", None)  # opt-in safe code; never str(exc)
        if isinstance(reason, str) and _SAFE_REASON.fullmatch(reason):
            err["reason"] = reason
        payload = {"err": err}
    try:
        text = json.dumps(payload)
    except MemoryError:
        text = json.dumps({"err": {"kind": "memory", "message": "memory limit exceeded"}})
    Path(out_path).write_text(text)
    return 0


# --------------------------------------------------------------------------- parent side


def _signal_name(rc: int) -> str:
    try:
        return signal.Signals(-rc).name
    except ValueError:
        return f"signal {-rc}"


def run_isolated(
    target: str,
    path: str | Path,
    *,
    memory_mb: int,
    cpu_s: int,
    wall_timeout_s: float,
    cancel_check: Callable[[], bool] | None = None,
    methods: Sequence[str] = ("rule",),
) -> Any:
    """Run TARGETS[target](path) in a child. Returns its decoded result.

    Raises IsolationError (limits/crash), PipelineCancelled, PipelineError (child-side
    pipeline errors, rebuilt with their category), or RuntimeError("child_exception:<Type>").
    """
    if target == "inspect":
        return _run_inspect_pooled(
            str(path),
            memory_mb=memory_mb,
            cpu_s=cpu_s,
            wall_timeout_s=wall_timeout_s,
            cancel_check=cancel_check,
        )
    workdir = tempfile.mkdtemp(prefix="qurylys-iso-")
    out_path = os.path.join(workdir, "result.json")
    err_path = os.path.join(workdir, "stderr.txt")
    try:
        with open(err_path, "wb") as err:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "qurylys.jobs.isolation",
                    target,
                    str(path),
                    out_path,
                    str(memory_mb),
                    str(cpu_s),
                    ",".join(methods),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=err,
                start_new_session=True,  # own process group: tesseract etc. die with it
            )
        deadline = time.monotonic() + wall_timeout_s
        try:
            while True:
                try:
                    rc = proc.wait(timeout=POLL_S)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if time.monotonic() > deadline:
                    _kill(proc)
                    raise IsolationError("timeout", f"wall-clock limit of {wall_timeout_s:.0f}s")
                if cancel_check is not None and cancel_check():
                    _kill(proc)
                    raise PipelineCancelled
        except BaseException:
            _kill(proc)
            raise
        # The leader is gone (cleanly or not) but its children (tesseract, ...) may live on
        # without any wall-clock supervisor: take the whole process group down with it.
        _kill_group(proc.pid)
        if rc != 0:
            tail = _tail(err_path)
            log.warning("isolation.child_failed", target=target, rc=rc, stderr_tail=tail)
            if rc == -signal.SIGXCPU:
                raise IsolationError("cpu", "CPU limit exceeded")
            if rc < 0:
                raise IsolationError("crashed", f"child killed by {_signal_name(rc)}")
            # MemoryError at interpreter level (import under RLIMIT_AS) exits 1 with a traceback
            kind = "memory" if "MemoryError" in tail else "crashed"
            raise IsolationError(kind, f"child exited with status {rc}")
        try:
            if os.path.getsize(out_path) > MAX_RESULT_BYTES:
                raise IsolationError("no_result", "child result too large")
            payload = json.loads(Path(out_path).read_text())
        except (OSError, ValueError) as exc:
            raise IsolationError("no_result", "child produced no readable result") from exc
        return _unwrap(payload)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _unwrap(payload: dict[str, Any]) -> Any:
    if "ok" in payload:
        return decode(payload["ok"])
    err = payload.get("err", {})
    kind = err.get("kind")
    if kind == "memory":
        raise IsolationError("memory", "memory limit exceeded")
    if kind == "pipeline":
        cls = TransientPipelineError if err.get("transient") else PermanentPipelineError
        raise cls(str(err.get("category", "pipeline_failed")), str(err.get("message", "")))
    raise ChildException(err.get("type"), err.get("reason"))


def _kill_group(pgid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL)


def _kill(proc: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError):
        proc.kill()
    proc.wait()


# --------------------------------------------------------------------------- inspect worker pool


class _Worker:
    """One supervised inspect_worker.py process (own session, JSON lines over pipes)."""

    def __init__(self, memory_mb: int) -> None:
        self.memory_mb = memory_mb
        self.tasks = 0
        self.idle_since = time.monotonic()
        self.proc = subprocess.Popen(
            [sys.executable, "-I", str(_WORKER_SCRIPT), str(memory_mb)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # own process group: killed as a unit
        )
        self._buf = b""

    def alive(self) -> bool:
        return self.proc.poll() is None

    def kill(self) -> None:
        _kill(self.proc)
        for fh in (self.proc.stdin, self.proc.stdout):
            if fh is not None:
                with contextlib.suppress(OSError):
                    fh.close()

    def call(
        self,
        path: str,
        cpu_s: int,
        deadline: float,
        cancel_check: Callable[[], bool] | None,
    ) -> dict[str, Any]:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        # wall_s lets the worker bound a task by itself (kernel alarm) if this process dies
        wall_s = max(1, int(deadline - time.monotonic()) + 1)
        request = json.dumps({"path": path, "cpu_s": cpu_s, "wall_s": wall_s}) + "\n"
        try:
            self.proc.stdin.write(request.encode())
            self.proc.stdin.flush()
        except OSError as exc:
            raise IsolationError("crashed", "inspect worker is gone") from exc
        fd = self.proc.stdout.fileno()
        while b"\n" not in self._buf:
            now = time.monotonic()
            if now > deadline:
                raise IsolationError("timeout", "wall-clock limit of inspection")
            if cancel_check is not None and cancel_check():
                raise PipelineCancelled
            ready, _, _ = select.select([fd], [], [], min(POLL_S, deadline - now))
            if not ready:
                continue
            chunk = os.read(fd, 4096)
            if not chunk:  # EOF: worker died (SIGXCPU, OOM kill, crash)
                rc = self.proc.wait()
                if rc == -signal.SIGXCPU:
                    raise IsolationError("cpu", "CPU limit exceeded")
                raise IsolationError("crashed", f"inspect worker exited with status {rc}")
            self._buf += chunk
            if len(self._buf) > MAX_REPLY_BYTES:
                raise IsolationError("no_result", "inspect reply too large")
        line, _, self._buf = self._buf.partition(b"\n")
        try:
            reply = json.loads(line)
        except ValueError as exc:
            raise IsolationError("no_result", "malformed inspect reply") from exc
        if not isinstance(reply, dict):
            raise IsolationError("no_result", "malformed inspect reply")
        return reply


_pool_lock = threading.Lock()
_idle: list[_Worker] = []
_pool_pid = os.getpid()
_reaper: threading.Timer | None = None


def _fork_before() -> None:
    # Never let a fork snapshot the lock while another thread holds it: the child would inherit
    # a locked lock with no owner. Taking it here waits for the holder to finish.
    _pool_lock.acquire()


def _fork_after_parent() -> None:
    _pool_lock.release()


def _fork_after_child() -> None:
    global _reaper, _pool_pid
    # We are the only thread and (via _fork_before) the logical owner of the lock.
    _idle.clear()  # the parent's workers and pipes are not ours (never killed from here)
    _reaper = None  # timer threads do not survive a fork
    _pool_pid = os.getpid()
    _pool_lock.release()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(
        before=_fork_before,
        after_in_parent=_fork_after_parent,
        after_in_child=_fork_after_child,
    )


def _pop_expired_locked(now: float) -> list[_Worker]:
    expired = [w for w in _idle if not w.alive() or now - w.idle_since >= IDLE_TTL_S]
    if expired:
        _idle[:] = [w for w in _idle if w not in expired]
    return expired


def _reap_expired() -> None:
    """Kill idle workers past their TTL (all of them, not just the one on top of the stack)."""
    with _pool_lock:
        stale = _pop_expired_locked(time.monotonic())
    for w in stale:
        w.kill()


def _schedule_reaper_locked() -> None:
    """Make sure a timer will look at the idle list once the oldest worker's TTL is over."""
    global _reaper
    if _reaper is not None:
        _reaper.cancel()  # re-armed below for the (possibly earlier) new earliest expiry
        _reaper = None
    if not _idle:
        return
    now = time.monotonic()
    delay = max(0.05, min(IDLE_TTL_S - (now - w.idle_since) for w in _idle) + 0.05)
    timer = threading.Timer(delay, _reaper_tick)
    timer.daemon = True
    _reaper = timer
    timer.start()


def _reaper_tick() -> None:
    global _reaper
    with _pool_lock:
        _reaper = None
        stale = _pop_expired_locked(time.monotonic())
        _schedule_reaper_locked()
    for w in stale:
        w.kill()


def _acquire_worker(memory_mb: int) -> _Worker:
    global _pool_pid
    now = time.monotonic()
    with _pool_lock:
        if _pool_pid != os.getpid():  # defensive: forked without the at-fork hooks
            _idle.clear()
            _pool_pid = os.getpid()
        stale = _pop_expired_locked(now)
        chosen: _Worker | None = None
        while _idle:
            w = _idle.pop()
            if w.memory_mb == memory_mb:
                chosen = w
                break
            stale.append(w)
    # Everything slow (kill, spawn) happens with the lock released.
    for w in stale:
        w.kill()
    return chosen if chosen is not None else _Worker(memory_mb)


def _release_worker(w: _Worker) -> None:
    keep = w.alive() and w.tasks < MAX_TASKS_PER_WORKER
    if keep:
        w.idle_since = time.monotonic()
        with _pool_lock:
            if len(_idle) < MAX_IDLE_WORKERS:
                _idle.append(w)
                _schedule_reaper_locked()
                return
    w.kill()


def shutdown_inspect_workers() -> None:
    """Kill every idle worker (atexit, tests)."""
    with _pool_lock:
        workers = list(_idle)
        _idle.clear()
    for w in workers:
        w.kill()


atexit.register(shutdown_inspect_workers)


def _run_inspect_pooled(
    path: str,
    *,
    memory_mb: int,
    cpu_s: int,
    wall_timeout_s: float,
    cancel_check: Callable[[], bool] | None,
) -> dict[str, Any]:
    deadline = time.monotonic() + wall_timeout_s
    worker = _acquire_worker(memory_mb)
    try:
        reply = worker.call(path, cpu_s, deadline, cancel_check)
    except BaseException:
        worker.kill()  # recycle after any error / timeout / cancel
        raise
    worker.tasks += 1
    ok = reply.get("ok")
    if (
        isinstance(ok, dict)
        and isinstance(ok.get("encrypted"), bool)
        and isinstance(ok.get("page_count"), int)
        and not isinstance(ok.get("page_count"), bool)
    ):
        _release_worker(worker)
        return {"encrypted": ok["encrypted"], "page_count": ok["page_count"]}
    worker.kill()  # any error reply: do not reuse a worker that just saw a bad file
    err = reply.get("err")
    kind = err.get("kind") if isinstance(err, dict) else None
    if kind == "memory":
        raise IsolationError("memory", "memory limit exceeded")
    if kind == "exception" and isinstance(err, dict):
        raise RuntimeError(f"child_exception:{str(err.get('type', 'unknown'))[:64]}")
    raise IsolationError("no_result", "unexpected inspect reply")


def _tail(path: str, limit: int = 600) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - limit))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


class SubprocessPipelineRunner:
    """PipelineRunner that parses in an isolated child. Limits come from Settings."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings

    def run(self, pdf_path: Path, methods: Sequence[str] | None = None) -> PipelineOutput:
        s = self._settings or get_settings()
        try:
            out = run_isolated(
                "pipeline",
                pdf_path,
                memory_mb=s.pipeline_memory_limit_mb,
                cpu_s=s.pipeline_cpu_limit_s,
                wall_timeout_s=s.pipeline_wall_timeout_s,
                cancel_check=current_cancel_check(),
                methods=tuple(methods or ("rule",)),
            )
        except IsolationError as exc:
            # Deterministic for a given file: retrying a PDF bomb would only burn the worker.
            raise PermanentPipelineError("resource_limit", f"{exc.kind}: {exc}") from exc
        except RuntimeError as exc:
            raise PermanentPipelineError("internal", str(exc)) from exc
        assert isinstance(out, PipelineOutput)
        return out


if __name__ == "__main__":
    raise SystemExit(_child_main(sys.argv[1:]))
