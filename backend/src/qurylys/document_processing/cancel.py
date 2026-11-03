"""Cooperative cancellation for long pipeline runs (finding #16).

The worker installs a check (`cancel_scope`) that reads `cancel_requested` from the database;
`pipeline.run` (in-process) and the subprocess supervisor (isolated mode) poll it between stages
and pages. No database access lives here: the document-processing package stays DB-free.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from contextvars import ContextVar

CancelCheck = Callable[[], bool]

_current: ContextVar[CancelCheck | None] = ContextVar("pipeline_cancel_check", default=None)


class PipelineCancelled(Exception):
    """The job was cancelled while the pipeline ran; partial results are discarded."""


def current_cancel_check() -> CancelCheck | None:
    return _current.get()


@contextlib.contextmanager
def cancel_scope(check: CancelCheck | None) -> Iterator[None]:
    token = _current.set(check)
    try:
        yield
    finally:
        _current.reset(token)


def raise_if_cancelled(check: CancelCheck | None) -> None:
    if check is not None and check():
        raise PipelineCancelled
