"""Process-level wiring: checkpointer, compiled graph and a per-session mutual-exclusion lock.

Checkpoint storage
- ``PostgresSaver`` (langgraph-checkpoint-postgres) creates its own tables
  (``checkpoint_migrations``, ``checkpoints``, ``checkpoint_blobs``, ``checkpoint_writes``) with
  hard-coded names; there is no table-prefix option. To keep them out of the application schema
  and outside Alembic's reach they live in a dedicated Postgres schema
  (``langgraph_checkpoints``) selected by ``search_path`` on the saver's own connections.
  ``setup()`` (idempotent, versioned by its own ``checkpoint_migrations`` table) runs on first use.
- No Alembic migration is involved; dropping the schema discards all review sessions.

Concurrency: a resume must run exclusively per session. ``pg_try_advisory_xact_lock`` on a held
transaction gives that across processes; a loser gets ``False`` (the API answers 409).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.sql import SQL, Identifier
from psycopg_pool import ConnectionPool
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from qurylys.agents.review_graph.backend import ReviewBackend
from qurylys.agents.review_graph.graph import ChatProvider, build_review_graph

CHECKPOINT_SCHEMA = "langgraph_checkpoints"

SessionLock = Callable[[str], AbstractContextManager[bool]]


@dataclass
class ReviewRuntime:
    graph: Any
    lock: SessionLock
    close: Callable[[], None]


def libpq_conninfo(sqlalchemy_url: str, database: str | None = None) -> str:
    url = make_url(sqlalchemy_url).set(drivername="postgresql")
    if database:
        url = url.set(database=database)
    return url.render_as_string(hide_password=False)


def make_postgres_checkpointer(
    conninfo: str, schema: str = CHECKPOINT_SCHEMA
) -> tuple[PostgresSaver, ConnectionPool[Connection[Any]]]:
    with Connection.connect(conninfo, autocommit=True) as c:
        c.execute(SQL("CREATE SCHEMA IF NOT EXISTS {}").format(Identifier(schema)))
    pool: ConnectionPool[Connection[Any]] = ConnectionPool(
        conninfo,
        min_size=1,
        max_size=10,
        open=True,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={schema}",
        },
    )
    saver = PostgresSaver(pool)
    saver.setup()
    return saver, pool


def postgres_session_lock(session_factory: Callable[[], Session]) -> SessionLock:
    @contextmanager
    def lock(session_id: str) -> Iterator[bool]:
        with session_factory() as s:
            got = bool(
                s.scalar(
                    text("SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"),
                    {"k": f"review-session:{session_id}"},
                )
            )
            try:
                yield got
            finally:
                s.rollback()  # releases the xact lock

    return lock


def thread_session_lock() -> SessionLock:
    """In-process variant for unit tests."""
    guard = threading.Lock()
    held: set[str] = set()

    @contextmanager
    def lock(session_id: str) -> Iterator[bool]:
        with guard:
            got = session_id not in held
            if got:
                held.add(session_id)
        try:
            yield got
        finally:
            if got:
                with guard:
                    held.discard(session_id)

    return lock


def build_postgres_runtime(
    conninfo: str,
    backend: ReviewBackend,
    session_factory: Callable[[], Session],
    *,
    chat_provider: ChatProvider | None = None,
) -> ReviewRuntime:
    saver, pool = make_postgres_checkpointer(conninfo)
    graph = build_review_graph(backend, saver, chat_provider=chat_provider)
    return ReviewRuntime(graph, postgres_session_lock(session_factory), pool.close)


def build_memory_runtime(
    backend: ReviewBackend,
    checkpointer: BaseCheckpointSaver[Any],
    *,
    chat_provider: ChatProvider | None = None,
) -> ReviewRuntime:
    graph = build_review_graph(backend, checkpointer, chat_provider=chat_provider)
    return ReviewRuntime(graph, thread_session_lock(), lambda: None)
