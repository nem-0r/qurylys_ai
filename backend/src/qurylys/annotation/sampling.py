"""Deterministic BoQ page sampling (seeded by task id + document id), fixed at task creation."""

from __future__ import annotations

import hashlib
import random
import uuid


def sample_pages(task_id: uuid.UUID, document_id: uuid.UUID, page_count: int, k: int) -> list[int]:
    """K distinct 1-based pages, sorted. Same inputs -> same pages on every platform (the seed
    is a SHA-256 of the ids, and ``random.Random.sample`` is stable for a given seed)."""
    if page_count < 1 or k < 1:
        return []
    seed = int.from_bytes(hashlib.sha256(f"{task_id}:{document_id}".encode()).digest()[:8], "big")
    rng = random.Random(seed)
    return sorted(rng.sample(range(1, page_count + 1), min(k, page_count)))
