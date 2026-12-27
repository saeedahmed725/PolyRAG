from __future__ import annotations

from collections.abc import Sequence

import pytest
from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient

from app.database.qdrant import (
    DENSE_VECTOR_SIZE,
    QdrantVectorStoreManager,
    build_workspace_filter,
    deterministic_point_id,
)
from app.embeddings.bge_m3 import EmbeddingOutput, SparseVectorData
from app.retrieval.retriever import HybridRetriever, LangChainHybridRetriever


def _unit_vec(index: int, size: int = DENSE_VECTOR_SIZE) -> list[float]:
    vec = [0.0] * size
    vec[index] = 1.0
    return vec


class _FakeEmbedder:
    def __init__(self, query_embedding: EmbeddingOutput) -> None:
        self._query_embedding = query_embedding

    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return [self._query_embedding for _ in texts]

    def encode_query(self, query: str) -> EmbeddingOutput:
        return self._query_embedding

    async def aencode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return self.encode(texts)

    async def aencode_query(self, query: str) -> EmbeddingOutput:
        return self._query_embedding


def _make_chunk(
    text: str,
    *,
    document_id: str,
    workspace_id: str,
    chunk_index: int,
    file_name: str = "policy.pdf",
) -> Document:
    return Document(
        page_content=text,
        metadata={
            "chunk_id": f"random-{document_id}-{chunk_index}",
            "document_id": document_id,
            "workspace_id": workspace_id,
            "chunk_index": chunk_index,
            "page_start": 1,
            "page_end": 1,
            "section": "Leave Policy",
            "language": "en",
            "file_name": file_name,
            "embedding_version": "bge-m3-v1",
        },
    )


def test_deterministic_point_id_is_stable() -> None:
    id1 = deterministic_point_id("doc-1", 0, "random-a")
    id2 = deterministic_point_id("doc-1", 0, "random-b")
    id3 = deterministic_point_id("doc-1", 1, "random-a")
    assert id1 == id2
    assert id1 != id3


def test_build_workspace_filter_rejects_empty_workspace() -> None:
    with pytest.raises(ValueError, match="workspace_id"):
        build_workspace_filter("")
    with pytest.raises(ValueError, match="workspace_id"):
        build_workspace_filter("   ")


@pytest.mark.asyncio
async def test_qdrant_idempotent_upsert_and_delete() -> None:
    client = AsyncQdrantClient(":memory:")
    manager = QdrantVectorStoreManager(client=client, collection_name="test_chunks")
    try:
        await manager.ensure_collection()
        await manager.ensure_collection()  # idempotent

        chunks_v1 = [
            _make_chunk("c0", document_id="doc-1", workspace_id="ws-1", chunk_index=0),
            _make_chunk("c1", document_id="doc-1", workspace_id="ws-1", chunk_index=1),
            _make_chunk("c2", document_id="doc-1", workspace_id="ws-1", chunk_index=2),
        ]
        embs_v1 = [
            EmbeddingOutput(dense=_unit_vec(i), sparse=SparseVectorData([i + 1], [0.5]))
            for i in range(3)
        ]
        assert await manager.upsert_chunks(chunks_v1, embs_v1) == 3
        count_v1 = (await client.count("test_chunks", exact=True)).count
        assert count_v1 == 3

        # Retry with fewer chunks must leave 0 stale/duplicate vectors.
        chunks_v2 = [
            _make_chunk("c0-new", document_id="doc-1", workspace_id="ws-1", chunk_index=0),
            _make_chunk("c1-new", document_id="doc-1", workspace_id="ws-1", chunk_index=1),
        ]
        embs_v2 = embs_v1[:2]
        assert (
            await manager.upsert_chunks(chunks_v2, embs_v2, replace_document_id="doc-1")
            == 2
        )
        count_v2 = (await client.count("test_chunks", exact=True)).count
        assert count_v2 == 2

        await manager.delete_document_chunks("doc-1", workspace_id="ws-1")
        count_after_delete = (await client.count("test_chunks", exact=True)).count
        assert count_after_delete == 0
    finally:
        await manager.close()


@pytest.mark.asyncio
async def test_hybrid_retriever_workspace_isolation_and_langchain_wrapper() -> None:
    client = AsyncQdrantClient(":memory:")
    manager = QdrantVectorStoreManager(client=client, collection_name="test_chunks")
    try:
        await manager.ensure_collection()
        chunks = [
            _make_chunk(
                "annual leave is 21 days",
                document_id="doc-ws1-a",
                workspace_id="ws-1",
                chunk_index=0,
            ),
            _make_chunk(
                "remote work policy",
                document_id="doc-ws1-b",
                workspace_id="ws-1",
                chunk_index=0,
            ),
            _make_chunk(
                "secret ws2 policy",
                document_id="doc-ws2-a",
                workspace_id="ws-2",
                chunk_index=0,
            ),
        ]
        embs = [
            EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0])),
            EmbeddingOutput(dense=_unit_vec(1), sparse=SparseVectorData([20], [1.0])),
            EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0])),
        ]
        await manager.upsert_chunks(chunks, embs)

        fake_embedder = _FakeEmbedder(
            EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0]))
        )
        retriever = HybridRetriever(
            client=client,
            embedder=fake_embedder,
            collection_name="test_chunks",
            alpha=0.5,
            dense_top_k=10,
            sparse_top_k=10,
            top_k=10,
        )

        # Workspace isolation: ws-1 never sees ws-2 vectors.
        ws1_results = await retriever.aretrieve("annual leave", workspace_id="ws-1")
        assert ws1_results
        assert all(r.payload["workspace_id"] == "ws-1" for r in ws1_results)
        assert ws1_results[0].payload["document_id"] == "doc-ws1-a"

        # Multi-document filter restricts to selected document_ids only.
        filtered = await retriever.aretrieve(
            "annual leave",
            workspace_id="ws-1",
            document_ids=["doc-ws1-b"],
        )
        assert [r.payload["document_id"] for r in filtered] == ["doc-ws1-b"]

        # Thin LangChain BaseRetriever wrapper works with .ainvoke().
        lc_retriever = LangChainHybridRetriever(
            retriever=retriever,
            workspace_id="ws-1",
            top_k=1,
        )
        docs = await lc_retriever.ainvoke("annual leave")
        assert len(docs) == 1
        assert docs[0].page_content == "annual leave is 21 days"
        assert docs[0].metadata["retrieval_score"] > 0.0
        assert docs[0].metadata["file_name"] == "policy.pdf"
    finally:
        await manager.close()
