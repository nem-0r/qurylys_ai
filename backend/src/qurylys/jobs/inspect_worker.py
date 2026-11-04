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
import sys
from typing import Any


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


def inspect(path: str) -> dict[str, Any]:
    import pymupdf

    with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
        if pdf.needs_pass or pdf.is_encrypted:
            return {"encrypted": True, "page_count": 0}
        return {"encrypted": False, "page_count": int(pdf.page_count)}


def handle(request: dict[str, Any]) -> dict[str, Any]:
    arm_cpu_limit(int(request.get("cpu_s", 30)))
    try:
        return {"ok": inspect(str(request["path"]))}
    except MemoryError:
        return {"err": {"kind": "memory"}}
    except Exception as exc:
        return {"err": {"kind": "exception", "type": type(exc).__name__}}


def main() -> int:
    memory_mb = int(sys.argv[1]) if len(sys.argv) > 1 else 1024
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
