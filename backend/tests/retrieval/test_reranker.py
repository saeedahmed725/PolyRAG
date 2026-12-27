from __future__ import annotations

from collections.abc import Sequence
from unittest.mock import MagicMock

import pytest
from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient

from app.database.qdrant import DENSE_VECTOR_SIZE, QdrantVectorStoreManager
from app.embeddings.bge_m3 import EmbeddingOutput, SparseVectorData
from app.retrieval.fusion import FusedResult
from app.retrieval.reranker import BGEReranker
from app.retrieval.retriever import HybridRetriever, fused_result_to_document


def _unit_vec(index: int, size: int = DENSE_VECTOR_SIZE) -> list[float]:
    vec = [0.0] * size
    vec[index] = 1.0
    return vec


class _FakeEmbedder:
    def __init__(self, emb: EmbeddingOutput) -> None:
        self._emb = emb

    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return [self._emb for _ in texts]

    def encode_query(self, query: str) -> EmbeddingOutput:
        return self._emb

    async def aencode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return self.encode(texts)

    async def aencode_query(self, query: str) -> EmbeddingOutput:
        return self._emb


def _fused(point_id: str, text: str, hybrid_score: float) -> FusedResult:
    return FusedResult(
        point_id=point_id,
        hybrid_score=hybrid_score,
        dense_score=hybrid_score,
        sparse_score=0.0,
        payload={"text": text, "workspace_id": "ws-1", "document_id": "doc-1"},
    )


def test_bge_reranker_empty_results() -> None:
    fake_model = MagicMock()
    reranker = BGEReranker(model=fake_model)
    assert reranker.rerank("query", []) == []
    fake_model.compute_score.assert_not_called()


def test_bge_reranker_single_scalar_score() -> None:
    fake_model = MagicMock()
    fake_model.compute_score.return_value = 0.87
    reranker = BGEReranker(model=fake_model)
    out = reranker.rerank("q", [_fused("p1", "hello", 0.5)])
    assert len(out) == 1
    assert out[0].rerank_score == pytest.approx(0.87)
    fake_model.compute_score.assert_called_once_with([["q", "hello"]], normalize=True)


def test_bge_reranker_reorders_and_slices_top_k() -> None:
    fake_model = MagicMock()
    fake_model.compute_score.return_value = [0.2, 0.95, 0.6]
    reranker = BGEReranker(model=fake_model)
    items = [
        _fused("p1", "first", 0.9),
        _fused("p2", "second", 0.5),
        _fused("p3", "third", 0.7),
    ]
    out = reranker.rerank("query", items, top_k=2)
    assert [r.point_id for r in out] == ["p2", "p3"]
    assert [r.rerank_score for r in out] == pytest.approx([0.95, 0.6])


@pytest.mark.asyncio
async def test_bge_reranker_async_path() -> None:
    fake_model = MagicMock()
    fake_model.compute_score.return_value = [0.1, 0.9]
    reranker = BGEReranker(model=fake_model)
    out = await reranker.arerank("q", [_fused("p1", "a", 0.8), _fused("p2", "b", 0.4)])
    assert [r.point_id for r in out] == ["p2", "p1"]


@pytest.mark.asyncio
async def test_hybrid_retriever_with_reranker_overrides_order_and_metadata() -> None:
    client = AsyncQdrantClient(":memory:")
    manager = QdrantVectorStoreManager(client=client, collection_name="test_rerank")
    try:
        await manager.ensure_collection()
        chunks = [
            Document(
                page_content="high hybrid low rerank",
                metadata={"document_id": "doc-1", "workspace_id": "ws-1", "chunk_index": 0},
            ),
            Document(
                page_content="low hybrid high rerank",
                metadata={"document_id": "doc-1", "workspace_id": "ws-1", "chunk_index": 1},
            ),
        ]
        embs = [
            EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([1], [1.0])),
            EmbeddingOutput(dense=_unit_vec(1), sparse=SparseVectorData([2], [0.2])),
        ]
        await manager.upsert_chunks(chunks, embs)

        fake_reranker_model = MagicMock()
        # First item has higher hybrid score, second item gets higher rerank score.
        fake_reranker_model.compute_score.return_value = [0.15, 0.92]
        reranker = BGEReranker(model=fake_reranker_model)

        retriever = HybridRetriever(
            client=client,
            embedder=_FakeEmbedder(
                EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([1], [1.0]))
            ),
            collection_name="test_rerank",
            dense_top_k=10,
            sparse_top_k=10,
            top_k=2,
            reranker=reranker,
            reranker_top_n=10,
        )
        results = await retriever.aretrieve("test query", workspace_id="ws-1")
        assert [r.payload["text"] for r in results] == [
            "low hybrid high rerank",
            "high hybrid low rerank",
        ]
        doc = fused_result_to_document(results[0])
        assert doc.metadata["rerank_score"] == pytest.approx(0.92)
        assert doc.metadata["retrieval_score"] == pytest.approx(0.92)
        assert "hybrid_score" in doc.metadata
    finally:
        await manager.close()
