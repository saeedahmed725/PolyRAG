"""Optional multilingual cross-encoder reranker (``BAAI/bge-reranker-v2-m3``).

Disabled by default (``POLYRAG_RERANKER_ENABLED=false``) so the 4 GiB VRAM
budget is not shared with BGE-M3 unless explicitly enabled for experiments or
production deployments with more headroom.
"""

from __future__ import annotations

import asyncio
import dataclasses
import threading
from collections.abc import Sequence
from typing import Any, Protocol

from app.core.config import Settings, get_settings
from app.retrieval.fusion import FusedResult

DEFAULT_RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"

_RERANKER_LOCK = threading.Lock()
_SCORE_LOCK = threading.Lock()
_RERANKER_CACHE: dict[tuple[str, str, bool], Any] = {}


class Reranker(Protocol):
    """Protocol implemented by optional retrieval rerankers."""

    def rerank(
        self,
        query: str,
        results: Sequence[FusedResult],
        *,
        top_k: int | None = None,
    ) -> list[FusedResult]: ...

    async def arerank(
        self,
        query: str,
        results: Sequence[FusedResult],
        *,
        top_k: int | None = None,
    ) -> list[FusedResult]: ...


def _resolve_device(requested: str) -> str:
    if requested != "auto":
        return requested
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def _load_reranker(model_name: str, device: str, use_fp16: bool) -> Any:
    cache_key = (model_name, device, use_fp16)
    with _RERANKER_LOCK:
        model = _RERANKER_CACHE.get(cache_key)
        if model is None:
            from FlagEmbedding import FlagReranker

            model = FlagReranker(model_name, use_fp16=use_fp16, device=device)
            _RERANKER_CACHE[cache_key] = model
        return model


class BGEReranker:
    """Lazy-loaded ``FlagReranker`` wrapper for cross-encoder reranking."""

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
        return _load_reranker(
            model_name=self._settings.reranker_model,
            device=device,
            use_fp16=use_fp16,
        )

    def rerank(
        self,
        query: str,
        results: Sequence[FusedResult],
        *,
        top_k: int | None = None,
    ) -> list[FusedResult]:
        """Score ``(query, chunk_text)`` pairs and return results re-ordered."""
        if top_k is not None and top_k <= 0:
            raise ValueError(f"top_k must be greater than 0, got {top_k}")
        if not results:
            return []

        pairs = [[query, str(item.payload.get("text", ""))] for item in results]
        model = self._get_model()
        with _SCORE_LOCK:
            raw_scores = model.compute_score(pairs, normalize=True)

        if isinstance(raw_scores, (int, float)):
            scores = [float(raw_scores)]
        else:
            scores = [float(s) for s in raw_scores]

        if len(scores) != len(results):
            raise ValueError(
                f"reranker score count mismatch: {len(scores)} != {len(results)}"
            )

        reranked = [
            dataclasses.replace(item, rerank_score=score)
            for item, score in zip(results, scores, strict=True)
        ]
        reranked.sort(
            key=lambda item: (
                -(item.rerank_score or 0.0),
                -item.hybrid_score,
                -item.dense_score,
                item.point_id,
            )
        )
        return reranked[:top_k] if top_k is not None else reranked

    async def arerank(
        self,
        query: str,
        results: Sequence[FusedResult],
        *,
        top_k: int | None = None,
    ) -> list[FusedResult]:
        """Run :meth:`rerank` in a worker thread."""
        return await asyncio.to_thread(self.rerank, query, results, top_k=top_k)
