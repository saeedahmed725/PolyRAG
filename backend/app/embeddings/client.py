"""HTTP client for the dedicated BGE-M3 embedding microservice."""

from __future__ import annotations

from collections.abc import Sequence

import httpx

from app.core.config import Settings, get_settings
from app.embeddings.bge_m3 import (
    BGEM3Embedder,
    Embedder,
    EmbeddingOutput,
    SparseVectorData,
)


def _parse_embeddings_response(data: dict) -> list[EmbeddingOutput]:
    items = data.get("embeddings") or []
    return [
        EmbeddingOutput(
            dense=[float(x) for x in item["dense"]],
            sparse=SparseVectorData(
                indices=[int(i) for i in item["sparse"]["indices"]],
                values=[float(v) for v in item["sparse"]["values"]],
            ),
        )
        for item in items
    ]


class RemoteBGEM3Embedder:
    """``Embedder`` implementation calling the singleton BGE-M3 HTTP service."""

    def __init__(
        self,
        service_url: str,
        *,
        timeout: float = 300.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = service_url.rstrip("/")
        self._timeout = timeout
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=self._base_url,
            timeout=timeout,
        )

    def _build_payload(
        self,
        texts: Sequence[str],
        batch_size: int | None,
        max_length: int | None,
    ) -> dict[str, object]:
        payload: dict[str, object] = {"texts": list(texts)}
        if batch_size is not None:
            payload["batch_size"] = batch_size
        if max_length is not None:
            payload["max_length"] = max_length
        return payload

    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        if not texts:
            return []
        resp = httpx.post(
            f"{self._base_url}/embed",
            json=self._build_payload(texts, batch_size, max_length),
            timeout=self._timeout,
        )
        resp.raise_for_status()
        return _parse_embeddings_response(resp.json())

    def encode_query(self, query: str) -> EmbeddingOutput:
        return self.encode([query])[0]

    async def aencode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        if not texts:
            return []
        resp = await self._client.post(
            "/embed",
            json=self._build_payload(texts, batch_size, max_length),
        )
        resp.raise_for_status()
        return _parse_embeddings_response(resp.json())

    async def aencode_query(self, query: str) -> EmbeddingOutput:
        return (await self.aencode([query]))[0]

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def build_embedder(settings: Settings | None = None) -> Embedder:
    """Return a remote client when ``embedding_service_url`` is configured, else local."""
    cfg = settings or get_settings()
    if cfg.embedding_service_url:
        return RemoteBGEM3Embedder(
            cfg.embedding_service_url,
            timeout=cfg.embedding_service_timeout,
        )
    return BGEM3Embedder(settings=cfg)
