"""Canonical JSON + SHA-256 helpers shared by dataset import, freeze and the call plan."""

import hashlib
import json
from typing import Any


def canonical_json(obj: Any) -> str:
    """Stable serialisation: sorted keys, no whitespace, UTF-8 characters kept as they are."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(obj: Any) -> str:
    return sha256_text(canonical_json(obj))


def git_commit() -> str:
    """`git rev-parse HEAD` of the checked-out code, or 'unknown' (recorded, informational)."""
    import subprocess
    from pathlib import Path

    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = done.stdout.strip()
    return sha if done.returncode == 0 and len(sha) >= 7 else "unknown"
