"""BGE-M3 dense + sparse embedding wrapper.

Uses ``FlagEmbedding.BGEM3FlagModel`` so dense embeddings (1024-d) and learned
sparse lexical weights are produced in a **single forward pass**. The loaded
model is cached process-wide and inference is serialized with a lock to stay
within the 4 GiB VRAM budget on the development machine.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import Settings, get_settings
from app.ingestion.chunking.tokens import MODEL_ID

logger = logging.getLogger(__name__)

_MODEL_LOCK = threading.Lock()
_ENCODE_LOCK = threading.Lock()
_MODEL_CACHE: dict[tuple[str, bool], Any] = {}


@dataclass(frozen=True)
class SparseVectorData:
    """Qdrant-ready sparse vector representation (sorted token IDs & weights)."""

    indices: list[int]
    values: list[float]


@dataclass(frozen=True)
class EmbeddingOutput:
    """Combined dense + sparse output produced by BGE-M3 in one forward pass."""

    dense: list[float]
    sparse: SparseVectorData


class Embedder(Protocol):
    """Protocol implemented by dense+sparse embedding providers."""

    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]: ...

    def encode_query(self, query: str) -> EmbeddingOutput: ...

    async def aencode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]: ...

    async def aencode_query(self, query: str) -> EmbeddingOutput: ...


def lexical_weights_to_sparse(weights: Mapping[str | int, float]) -> SparseVectorData:
    """Convert BGE-M3 ``lexical_weights`` dict into sorted ``(indices, values)``.

    Non-positive weights are dropped. Keys are cast to ``int`` and values to
    ``float`` so the output can be passed directly to Qdrant ``SparseVector``.
    """
    if not weights:
        return SparseVectorData(indices=[], values=[])
    pairs = sorted(
        ((int(token_id), float(weight)) for token_id, weight in weights.items() if float(weight) > 0.0),
        key=lambda item: item[0],
    )
    if not pairs:
        return SparseVectorData(indices=[], values=[])
    return SparseVectorData(
        indices=[token_id for token_id, _ in pairs],
        values=[weight for _, weight in pairs],
    )


def _resolve_device(requested: str) -> str:
    if requested != "auto":
        return requested
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def _load_model(device: str, use_fp16: bool) -> Any:
    cache_key = (device, use_fp16)
    with _MODEL_LOCK:
        model = _MODEL_CACHE.get(cache_key)
        if model is None:
            import torch
            from FlagEmbedding import BGEM3FlagModel

            started = time.monotonic()
            logger.info(
                "Loading %s on device=%s (fp16=%s, torch=%s, cuda_available=%s)",
                MODEL_ID,
                device,
                use_fp16,
                torch.__version__,
                torch.cuda.is_available(),
            )
            model = BGEM3FlagModel(MODEL_ID, use_fp16=use_fp16, device=device)
            logger.info(
                "Loaded %s on device=%s in %dms",
                MODEL_ID,
                device,
                int((time.monotonic() - started) * 1000),
            )
            _MODEL_CACHE[cache_key] = model
        return model


class BGEM3Embedder:
    """Single-pass BGE-M3 embedder producing dense and sparse vectors."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        model: Any = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._injected_model = model

    def _get_model(self) -> Any:
        if self._injected_model is not None:
            return self._injected_model
        device = _resolve_device(self._settings.embedding_device)
        use_fp16 = bool(self._settings.embedding_use_fp16 and device == "cuda")
        return _load_model(device=device, use_fp16=use_fp16)

    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        """Encode ``texts`` into dense and sparse embeddings in one pass."""
        if not texts:
            return []
        effective_batch_size = (
            batch_size if batch_size is not None else self._settings.embedding_batch_size
        )
        effective_max_length = (
            max_length if max_length is not None else self._settings.doc_max_len
        )
        model = self._get_model()
        started = time.monotonic()
        with _ENCODE_LOCK:
            raw = model.encode(
                list(texts),
                batch_size=effective_batch_size,
                max_length=effective_max_length,
                return_dense=True,
                return_sparse=True,
                return_colbert_vecs=False,
            )
        logger.info(
            "BGE-M3 encoded %d text(s) on device=%s (max_length=%d) in %dms",
            len(texts),
            _resolve_device(self._settings.embedding_device),
            effective_max_length,
            int((time.monotonic() - started) * 1000),
        )
        dense_vecs = raw["dense_vecs"]
        lexical_weights = raw["lexical_weights"]
        return [
            EmbeddingOutput(
                dense=[float(x) for x in dense],
                sparse=lexical_weights_to_sparse(weights),
            )
            for dense, weights in zip(dense_vecs, lexical_weights, strict=True)
        ]

    def encode_query(self, query: str) -> EmbeddingOutput:
        """Encode a single query string."""
        return self.encode([query])[0]

    async def aencode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        """Run :meth:`encode` in a worker thread so the event loop stays free."""
        return await asyncio.to_thread(
            self.encode,
            texts,
            batch_size=batch_size,
            max_length=max_length,
        )

    async def aencode_query(self, query: str) -> EmbeddingOutput:
        """Run :meth:`encode_query` in a worker thread."""
        return await asyncio.to_thread(self.encode_query, query)
