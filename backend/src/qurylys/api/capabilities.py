"""Small dependency probes; never inspect documents, mutate indexes or load models."""

import asyncio
import os
import tempfile
from pathlib import Path

import httpx
import psycopg
from sqlalchemy.engine import make_url

from qurylys.core.config import get_settings
from qurylys.storage.capacity import capacity


def storage_state() -> str:
    """Exercise create/write/fsync/read/remove on each local storage area.

    Fixed work (four bytes per area, no traversal). Like uploads, this assumes a local
    filesystem: a hung kernel/filesystem cannot be interrupted by a Python deadline.
    Only uniquely named probe files are removed; existing blobs are never opened.
    """
    root = get_settings().storage_root
    try:
        for area in ("tmp", "originals", "derived"):
            directory = root / area
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            _probe_directory(directory)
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
