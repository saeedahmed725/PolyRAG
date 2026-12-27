"""Tests for the singleton BGE-M3 embedding microservice and remote client."""

from __future__ import annotations

from collections.abc import Sequence

import httpx
import pytest
from fastapi.testclient import TestClient

from app.embeddings.bge_m3 import EmbeddingOutput, SparseVectorData
from app.embeddings.client import RemoteBGEM3Embedder
from app.embeddings.server import create_embedding_app


class _FakeEmbedder:
    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return [
            EmbeddingOutput(
                dense=[float(idx + 1), 0.5],
                sparse=SparseVectorData(indices=[1, 2], values=[0.75, 0.25]),
            )
            for idx, _text in enumerate(texts)
        ]

    def encode_query(self, query: str) -> EmbeddingOutput:
        return self.encode([query])[0]

    async def aencode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return self.encode(texts, batch_size=batch_size, max_length=max_length)

    async def aencode_query(self, query: str) -> EmbeddingOutput:
        return self.encode_query(query)


def test_embedding_service_health_and_embed() -> None:
    app = create_embedding_app(embedder=_FakeEmbedder())
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_empty = client.post("/embed", json={"texts": []})
        assert r_empty.status_code == 200
        assert r_empty.json() == {"embeddings": []}

        r_embed = client.post("/embed", json={"texts": ["hello", "مرحبا"]})
        assert r_embed.status_code == 200
        items = r_embed.json()["embeddings"]
        assert len(items) == 2
        assert items[0]["dense"] == [1.0, 0.5]
        assert items[1]["sparse"] == {"indices": [1, 2], "values": [0.75, 0.25]}


@pytest.mark.asyncio
async def test_remote_embedder_round_trip() -> None:
    app = create_embedding_app(embedder=_FakeEmbedder())
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as http_client,
    ):
        remote = RemoteBGEM3Embedder("http://test", client=http_client)
        outputs = await remote.aencode(["first", "second"])
        assert len(outputs) == 2
        assert outputs[0].dense == [1.0, 0.5]
        assert outputs[1].sparse.indices == [1, 2]

        q_out = await remote.aencode_query("single")
        assert q_out.dense == [1.0, 0.5]
