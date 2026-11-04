"""Long-lived upload-inspection worker (spawned by `qurylys.jobs.isolation`).

Standalone on purpose: it is started as a script (`python -I inspect_worker.py`), imports only
the standard library and PyMuPDF, never `qurylys.*` (no pydantic/structlog/tables/OCR/onnxruntime),
so a spawn costs ~interpreter + `import pymupdf` and is paid once per worker, not per upload.

Protocol (one JSON object per line):
  parent -> worker  {"path": str, "cpu_s": int}
  worker -> parent  {"ok": {"encrypted": bool, "page_count": int}}
                  | {"err": {"kind": "memory"}} | {"err": {"kind": "exception", "type": str}}
The reply goes through a private duplicate of the original stdout; fd 1 itself is pointed at
stderr so stray native-library prints can never corrupt the protocol. stdin EOF (parent gone)
ends the worker. The parent enforces the wall clock and SIGKILLs the process group.

Limits: RLIMIT_AS once at start (Linux; macOS does not enforce it). RLIMIT_CPU is re-armed per
task as `cpu already used + cpu_s`, so one task's budget does not erode with worker age; SIGXCPU
kills the worker. The parent recycles the worker after any error and every N tasks.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import threading
import time
from typing import Any

PARENT_POLL_S = 1.0
WALL_GRACE_S = 3  # the parent enforces the wall clock first; this alarm is the backstop


def apply_address_space_limit(memory_mb: int) -> None:
    import resource

    limit = memory_mb * 1024 * 1024
    try:
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard != resource.RLIM_INFINITY:
            limit = min(limit, hard)
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ValueError, OSError):
        pass  # best effort (macOS refuses); the parent's wall timeout still applies


def arm_cpu_limit(cpu_s: int) -> None:
    """Soft RLIMIT_CPU = CPU time used so far + cpu_s (hard limit left untouched)."""
    import resource

    try:
        usage = resource.getrusage(resource.RUSAGE_SELF)
        used = int(usage.ru_utime + usage.ru_stime) + 1
        _, hard = resource.getrlimit(resource.RLIMIT_CPU)
        soft = used + max(1, cpu_s)
        if hard != resource.RLIM_INFINITY:
            soft = min(soft, hard)
        resource.setrlimit(resource.RLIMIT_CPU, (soft, hard))
    except (ValueError, OSError):
        pass


def arm_wall_limit(wall_s: int) -> None:
    """Kernel-level backstop: with no handler SIGALRM kills the process even while it is stuck in
    a native call that never returns to Python (and never releases the GIL)."""
    signal.alarm(max(1, wall_s) + WALL_GRACE_S)


def disarm_wall_limit() -> None:
    signal.alarm(0)


def start_parent_watchdog(parent_pid: int, poll_s: float = PARENT_POLL_S) -> threading.Thread:
    """Exit when the parent is gone (re-parented): stdin EOF is only seen between tasks."""

    def watch() -> None:
        while True:
            time.sleep(poll_s)
            if os.getppid() != parent_pid:
                os._exit(75)

    t = threading.Thread(target=watch, name="parent-watchdog", daemon=True)
    t.start()
    return t


def set_parent_death_signal() -> None:
    """Linux: have the kernel SIGKILL us the moment the parent dies (no-op elsewhere)."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes

        ctypes.CDLL(None).prctl(1, int(signal.SIGKILL), 0, 0, 0)  # PR_SET_PDEATHSIG
    except Exception:
        pass


def inspect(path: str) -> dict[str, Any]:
    import pymupdf

    with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
        if pdf.needs_pass or pdf.is_encrypted:
            return {"encrypted": True, "page_count": 0}
        return {"encrypted": False, "page_count": int(pdf.page_count)}


def handle(request: dict[str, Any]) -> dict[str, Any]:
    arm_cpu_limit(int(request.get("cpu_s", 30)))
    wall = request.get("wall_s")
    if isinstance(wall, int) and not isinstance(wall, bool) and wall > 0:
        arm_wall_limit(wall)
    try:
        return {"ok": inspect(str(request["path"]))}
    except MemoryError:
        return {"err": {"kind": "memory"}}
    except Exception as exc:
        return {"err": {"kind": "exception", "type": type(exc).__name__}}
    finally:
        disarm_wall_limit()


def main() -> int:
    memory_mb = int(sys.argv[1]) if len(sys.argv) > 1 else 1024
    parent_pid = os.getppid()
    set_parent_death_signal()
    if os.getppid() != parent_pid:  # parent died before the signal was armed
        return 75
    start_parent_watchdog(parent_pid)
    reply_fd = os.dup(1)
    os.dup2(2, 1)  # stray prints go to stderr, never into the protocol stream
    apply_address_space_limit(memory_mb)
    import pymupdf  # noqa: F401  (preload: this is the whole point of the long-lived worker)

    with os.fdopen(reply_fd, "w", buffering=1) as out:
        for line in sys.stdin:
            try:
                reply = handle(json.loads(line))
            except MemoryError:
                reply = {"err": {"kind": "memory"}}
            except Exception as exc:
                reply = {"err": {"kind": "exception", "type": type(exc).__name__}}
            out.write(json.dumps(reply) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
