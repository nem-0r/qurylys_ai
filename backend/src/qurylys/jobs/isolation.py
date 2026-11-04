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

Disable with QURYLYS_PIPELINE_ISOLATION=false (falls back to in-process, e.g. debugging).
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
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


class IsolationError(Exception):
    """The child exceeded a limit or died. `kind`: timeout | cpu | memory | crashed | no_result."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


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


TARGETS: dict[str, Callable[[str, tuple[str, ...]], Any]] = {
    "pipeline": _target_pipeline,
    "inspect": _target_inspect,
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
        payload = {"err": {"kind": "exception", "type": type(exc).__name__}}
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
    raise RuntimeError(f"child_exception:{err.get('type', 'unknown')}")


def _kill(proc: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError):
        proc.kill()
    proc.wait()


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
