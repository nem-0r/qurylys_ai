"""Small dependency probes; never inspect documents, mutate indexes or load models."""

import asyncio
import os
import tempfile
import threading
import time
from pathlib import Path

import httpx
import psycopg
from sqlalchemy.engine import make_url

from qurylys.core.config import get_settings
from qurylys.storage.capacity import capacity

_STORAGE_TTL_S = 10.0
_storage_cache: dict[str, tuple[float, str]] = {}
_storage_lock = threading.Lock()


def reset_storage_state_cache() -> None:
    with _storage_lock:
        _storage_cache.clear()


def storage_state() -> str:
    """Write/fsync/read/remove probe in `tmp/` only; result cached for ~10 s.

    Never creates directories: a missing or unmounted storage root (or `tmp/`) must surface
    as `unavailable`, not be silently recreated on the wrong filesystem. `originals/` and
    `derived/` are never written to by health checks. Capacity comes from the cached usage
    counter (no tree walk). Like uploads, this assumes a local filesystem: a hung kernel
    cannot be interrupted by a Python deadline.
    """
    root = get_settings().storage_root
    key = str(root)
    now = time.monotonic()
    with _storage_lock:
        cached = _storage_cache.get(key)
        if cached is not None and now - cached[0] < _STORAGE_TTL_S:
            return cached[1]
    state = _storage_state_uncached(root)
    with _storage_lock:
        _storage_cache[key] = (time.monotonic(), state)
    return state


def _storage_state_uncached(root: Path) -> str:
    try:
        _probe_directory(root / "tmp")
    except OSError:
        return "unavailable"
    try:
        if not capacity(root).allows(get_settings().max_upload_bytes):
            return "capacity-exhausted"
    except OSError:
        return "unavailable"
    return "ok"


def _probe_directory(directory: Path) -> None:
    with tempfile.NamedTemporaryFile(prefix=".health-", dir=directory) as probe:
        probe.write(b"qa\x00\n")
        probe.flush()
        os.fsync(probe.fileno())
        probe.seek(0)
        if probe.read() != b"qa\x00\n":
            raise OSError("storage probe read mismatch")


def qdrant_state() -> str:
    """Optional dependency: at most two requests with one-second transport timeouts.

    Check both URLs when indexing and chat use different Qdrant instances. Readiness
    of the server does not establish collection completeness or retrieval quality.
    No retries; OS DNS resolution is outside httpx's transport deadlines.
    """
    from qurylys.api.v1.chat import get_chat_settings
    from qurylys.retrieval.indexing import get_index_settings

    index = get_index_settings()
    chat = get_chat_settings()
    urls = set()
    if index.enabled:
        urls.add(index.qdrant_url.rstrip("/"))
    if chat.model_config_or_none() is not None:
        urls.add(chat.qdrant_url.rstrip("/"))
    if not urls:
        return "disabled"
    try:
        with httpx.Client(timeout=1.0, trust_env=False, follow_redirects=False) as client:
            for url in sorted(urls):
                response = client.get(url + "/readyz")
                if response.status_code != 200:
                    return "unavailable"
    except (httpx.HTTPError, ValueError):
        return "unavailable"
    return "ok"


async def _database_check(timeout: float = 2.0) -> str:
    """Fresh client probe; close a timed-out socket before cancelling its task.

    Psycopg normally tries remote query cancellation (up to ten extra seconds).
    This disposable connection needs no recovery: local close avoids waiting for
    a paused server to acknowledge cancellation.
    """
    connection = None

    async def probe() -> None:
        nonlocal connection
        url = make_url(get_settings().database_url).set(drivername="postgresql")
        connection = await psycopg.AsyncConnection.connect(
            url.render_as_string(hide_password=False), connect_timeout=2, autocommit=True
        )
        await connection.execute("SELECT 1")

    task = asyncio.create_task(probe())
    try:
        done, _ = await asyncio.wait({task}, timeout=timeout)
        if not done:
            return "unavailable"
        await task
        return "ok"
    except psycopg.Error:
        return "unavailable"
    finally:
        # close() finishes the local libpq socket without acquiring the query lock.
        # Do this before task.cancel(), which would otherwise try remote cancel.
        if connection is not None:
            await connection.close()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def database_state() -> str:
    """Called from the synchronous readiness handler's worker thread."""
    return asyncio.run(_database_check())
