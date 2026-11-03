"""Tool-trace sinks. DB persistence is a follow-up; for now memory and/or JSONL.

Never log document text: entries carry tool name, args, status, timing and a short summary.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from pathlib import Path
from typing import Protocol

from qurylys.agents.schemas import ToolTraceEntry


class TraceSink(Protocol):
    def write(self, *, project_id: str, conversation_id: str, entry: ToolTraceEntry) -> None: ...


class InMemoryTraceSink:
    def __init__(self, maxlen: int = 1000) -> None:
        self.entries: deque[dict[str, object]] = deque(maxlen=maxlen)

    def write(self, *, project_id: str, conversation_id: str, entry: ToolTraceEntry) -> None:
        self.entries.append(
            {"project_id": project_id, "conversation_id": conversation_id, **entry.model_dump()}
        )


class JsonlTraceSink:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def write(self, *, project_id: str, conversation_id: str, entry: ToolTraceEntry) -> None:
        row = {"project_id": project_id, "conversation_id": conversation_id, **entry.model_dump()}
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class CompositeTraceSink:
    def __init__(self, *sinks: TraceSink) -> None:
        self._sinks = sinks

    def write(self, *, project_id: str, conversation_id: str, entry: ToolTraceEntry) -> None:
        for s in self._sinks:
            s.write(project_id=project_id, conversation_id=conversation_id, entry=entry)
