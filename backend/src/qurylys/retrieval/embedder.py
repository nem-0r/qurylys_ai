"""Embedding models behind a small protocol.

Concepts (for the learning log):
- An embedding model maps text -> a fixed-size float vector (a 1-D tensor; here 384 values,
  dtype float32). Texts with similar meaning land close together; we compare by cosine
  similarity, which equals the dot product once vectors are L2-normalised
  (``normalize_embeddings=True``).
- Device: ``mps`` is Apple's GPU backend for PyTorch; we pick it when available, else ``cpu``.
  The model is tiny, so CPU is also fine; MPS shares unified memory with the OS (8 GB total).
- ``torch.inference_mode()`` disables autograd bookkeeping (no gradients are ever needed),
  saving memory and time. sentence-transformers' ``encode`` already runs under it; we wrap the
  call explicitly so the guarantee does not depend on library internals.
- E5 models were trained with prefixes: ``"query: "`` for questions and ``"passage: "`` for
  documents. Omitting them measurably hurts quality, so the embedder adds them itself.
- Batches are small (default 8) to cap peak activation memory; sequences longer than
  ``max_seq_length`` tokens are truncated.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from qurylys.inference.base import CallPurpose, LedgerEntry, ModelConfig

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

E5_MODEL_ID = "intfloat/multilingual-e5-small"
# Pinned Hugging Face commit of E5_MODEL_ID (== the cached snapshot). A moved ``main`` must never
# silently change vectors under an existing index: bump together with the index version.
E5_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
E5_DIM = 384


class Embedder(Protocol):
    @property
    def model_id(self) -> str: ...

    @property
    def dim(self) -> int: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


LedgerHook = Callable[[LedgerEntry], None]


class E5Embedder:
    """multilingual-e5-small (RU/KK/EN), lazy-loaded, explicitly unloadable."""

    def __init__(
        self,
        model_id: str = E5_MODEL_ID,
        *,
        revision: str | None = E5_REVISION,
        device: str | None = None,
        batch_size: int = 8,
        max_seq_length: int = 512,
        on_ledger: LedgerHook | None = None,
        max_concurrency: int = 2,
    ) -> None:
        self._model_id = model_id
        self._revision = revision
        self._state = "unloaded"  # unloaded | loading | ready | failed
        self.last_error: str | None = None
        self._device_pref = device
        self._batch_size = batch_size
        self._max_seq_length = max_seq_length
        self._on_ledger = on_ledger
        self._model: SentenceTransformer | None = None
        self._load_lock = threading.Lock()
        self._infer_sem = threading.BoundedSemaphore(max_concurrency)
        self.device: str | None = None

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def dim(self) -> int:
        return E5_DIM

    @property
    def revision(self) -> str | None:
        return self._revision

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def state(self) -> str:
        """unloaded | loading | ready | failed (for readiness reporting)."""
        return self._state

    def _build_model(self) -> SentenceTransformer:
        import torch
        from sentence_transformers import SentenceTransformer

        self.device = self._device_pref or ("mps" if torch.backends.mps.is_available() else "cpu")
        model = SentenceTransformer(self._model_id, device=self.device, revision=self._revision)
        model.max_seq_length = self._max_seq_length
        return model

    def load(self) -> None:
        """Single-flight: concurrent callers (warmup, chat, workers' threads) wait for ONE load."""
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:  # loaded by the thread we waited for
                return
            self._state = "loading"
            try:
                model = self._build_model()
            except Exception as exc:
                self._state = "failed"
                self.last_error = type(exc).__name__
                raise
            self._model = model
            self._state = "ready"
            self.last_error = None

    def unload(self) -> None:
        """Drop the model and release accelerator memory."""
        import gc

        with self._load_lock:
            self._model = None
            self._state = "unloaded"
        gc.collect()
        try:
            import torch

            if torch.backends.mps.is_available():
                torch.mps.empty_cache()
        except Exception:
            pass

    def _encode(self, prefixed: list[str]) -> list[list[float]]:
        import torch

        self.load()
        assert self._model is not None
        started = time.perf_counter()
        with self._infer_sem, torch.inference_mode():  # bounded concurrent inference
            arr = self._model.encode(
                prefixed,
                batch_size=self._batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        if self._on_ledger is not None:
            self._on_ledger(
                LedgerEntry(
                    purpose=CallPurpose.EMBEDDING,
                    config=ModelConfig(
                        provider="local_sentence_transformers",
                        model_id=self._model_id,
                        extra={"device": self.device, "batch_size": self._batch_size},
                    ),
                    is_hosted=False,
                    outcome="ok",
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
            )
        return [[float(x) for x in row] for row in arr]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._encode([f"passage: {t}" for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([f"query: {text}"])[0]


_TOKEN = re.compile(r"\w+", re.UNICODE)


class HashingEmbedder:
    """Deterministic bag-of-words test double (no model download).

    Tokens are hashed into ``dim`` buckets and the vector is L2-normalised, so texts that share
    words have higher cosine similarity. Good enough to exercise the index in tests.
    """

    def __init__(self, dim: int = 64) -> None:
        self._dim = dim

    @property
    def model_id(self) -> str:
        return f"hashing-{self._dim}"

    @property
    def dim(self) -> int:
        return self._dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self._dim
        for tok in _TOKEN.findall(text.lower()):
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=4).digest(), "big")
            v[h % self._dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)
