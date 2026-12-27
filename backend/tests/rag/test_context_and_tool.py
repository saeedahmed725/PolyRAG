from __future__ import annotations

from collections.abc import Sequence

import pytest
from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient

from app.database.qdrant import DENSE_VECTOR_SIZE, QdrantVectorStoreManager
from app.embeddings.bge_m3 import EmbeddingOutput, SparseVectorData
from app.rag.chain import RetrievalContext, build_search_documents_tool
from app.rag.context_builder import build_citations, format_context_for_llm
from app.retrieval.fusion import FusedResult
from app.retrieval.retriever import HybridRetriever


def _unit_vec(index: int, size: int = DENSE_VECTOR_SIZE) -> list[float]:
    vec = [0.0] * size
    vec[index] = 1.0
    return vec


class _FakeEmbedder:
    def _make(self) -> EmbeddingOutput:
        return EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0]))

    def encode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return [self._make() for _ in texts]

    def encode_query(self, query: str) -> EmbeddingOutput:
        return self._make()

    async def aencode(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[EmbeddingOutput]:
        return self.encode(texts)

    async def aencode_query(self, query: str) -> EmbeddingOutput:
        return self._make()


def test_format_context_and_citations() -> None:
    assert "No relevant passages" in format_context_for_llm([])

    fused = [
        FusedResult(
            point_id="p1",
            hybrid_score=0.81234,
            dense_score=0.75,
            sparse_score=0.87468,
            payload={
                "chunk_id": "c1",
                "document_id": "d1",
                "file_name": "policy.pdf",
                "page_start": 4,
                "page_end": 5,
                "section": "Annual Leave",
                "language": "en",
                "text": "Employees receive 21 days of annual leave.",
            },
        )
    ]
    ctx = format_context_for_llm(fused)
    assert "[Source 1] policy.pdf (pp. 4-5) | Section: Annual Leave" in ctx
    assert "21 days" in ctx

    citations = build_citations(fused)
    assert len(citations) == 1
    assert citations[0].chunk_id == "c1"
    assert citations[0].retrieval_score == pytest.approx(0.8123)
    assert citations[0].page_start == 4
    assert citations[0].page_end == 5


@pytest.mark.asyncio
async def test_search_documents_tool_enforces_workspace_isolation() -> None:
    client = AsyncQdrantClient(":memory:")
    manager = QdrantVectorStoreManager(client=client, collection_name="tool_test")
    try:
        await manager.ensure_collection()
        chunks = [
            Document(
                page_content="ws1 secret leave policy 21 days",
                metadata={
                    "chunk_id": "c-ws1",
                    "document_id": "d1",
                    "workspace_id": "ws-1",
                    "chunk_index": 0,
                    "file_name": "ws1.pdf",
                    "page_start": 4,
                    "page_end": 4,
                },
            ),
            Document(
                page_content="ws2 private doc",
                metadata={
                    "chunk_id": "c-ws2",
                    "document_id": "d2",
                    "workspace_id": "ws-2",
                    "chunk_index": 0,
                    "file_name": "ws2.pdf",
                    "page_start": 1,
                    "page_end": 1,
                },
            ),
        ]
        embs = [
            EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0])),
            EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0])),
        ]
        await manager.upsert_chunks(chunks, embs)

        retriever = HybridRetriever(
            client=client,
            embedder=_FakeEmbedder(),
            collection_name="tool_test",
        )
        search_tool = build_search_documents_tool(
            retriever,
            RetrievalContext(workspace_id="ws-1", user_id="u-1"),
        )
        tool_msg = await search_tool.ainvoke(
            {"args": {"query": "annual leave"}, "id": "call-1", "name": "search_documents", "type": "tool_call"}
        )
        assert "ws1.pdf" in tool_msg.content
        assert "ws2.pdf" not in tool_msg.content
        assert isinstance(tool_msg.artifact, list)
        assert len(tool_msg.artifact) == 1
        assert tool_msg.artifact[0]["file_name"] == "ws1.pdf"
    finally:
        await manager.close()
