"""High-level hybrid retriever and thin LangChain ``BaseRetriever`` wrapper."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import (
    AsyncCallbackManagerForRetrieverRun,
    CallbackManagerForRetrieverRun,
)
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict
from qdrant_client import AsyncQdrantClient

from app.core.config import Settings, get_settings
from app.database.qdrant import build_workspace_filter
from app.embeddings.bge_m3 import BGEM3Embedder, Embedder
from app.retrieval.dense import search_dense
from app.retrieval.fusion import FusedResult, fuse_raw_hybrid
from app.retrieval.reranker import BGEReranker, Reranker
from app.retrieval.sparse import search_sparse


class HybridRetriever:
    """Framework-independent BGE-M3 dense+sparse hybrid retriever."""

    def __init__(
        self,
        client: AsyncQdrantClient,
        embedder: Embedder,
        *,
        collection_name: str = "polyrag_chunks",
        alpha: float = 0.5,
        dense_top_k: int = 30,
        sparse_top_k: int = 30,
        top_k: int = 10,
        reranker: Reranker | None = None,
        reranker_top_n: int = 20,
    ) -> None:
        self.client = client
        self.embedder = embedder
        self.collection_name = collection_name
        self.alpha = alpha
        self.dense_top_k = dense_top_k
        self.sparse_top_k = sparse_top_k
        self.top_k = top_k
        self.reranker = reranker
        self.reranker_top_n = reranker_top_n

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        client: AsyncQdrantClient | None = None,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
    ) -> HybridRetriever:
        cfg = settings or get_settings()
        qdrant_client = client or AsyncQdrantClient(url=cfg.qdrant_url, api_key=cfg.qdrant_api_key)
        emb = embedder or BGEM3Embedder(settings=cfg)
        active_reranker = reranker or (BGEReranker(settings=cfg) if cfg.reranker_enabled else None)
        return cls(
            client=qdrant_client,
            embedder=emb,
            collection_name=cfg.qdrant_collection,
            alpha=cfg.hybrid_alpha,
            dense_top_k=cfg.dense_top_k,
            sparse_top_k=cfg.sparse_top_k,
            top_k=cfg.retrieval_top_k,
            reranker=active_reranker,
            reranker_top_n=cfg.reranker_top_n,
        )

    async def aretrieve(
        self,
        query: str,
        *,
        workspace_id: str,
        document_ids: Sequence[str] | None = None,
        top_k: int | None = None,
        alpha: float | None = None,
    ) -> list[FusedResult]:
        """Retrieve and raw-hybrid-fuse top chunks scoped to ``workspace_id``."""
        query_filter = build_workspace_filter(workspace_id, document_ids)
        query_emb = await self.embedder.aencode_query(query)
        dense_hits, sparse_hits = await asyncio.gather(
            search_dense(
                self.client,
                self.collection_name,
                query_emb.dense,
                query_filter=query_filter,
                limit=self.dense_top_k,
                with_vectors=True,
            ),
            search_sparse(
                self.client,
                self.collection_name,
                query_emb.sparse,
                query_filter=query_filter,
                limit=self.sparse_top_k,
                with_vectors=True,
            ),
        )
        final_top_k = self.top_k if top_k is None else top_k
        fusion_top_k = max(final_top_k, self.reranker_top_n) if self.reranker is not None else final_top_k
        fused = fuse_raw_hybrid(
            dense_hits,
            sparse_hits,
            query_dense=query_emb.dense,
            query_sparse=query_emb.sparse,
            alpha=self.alpha if alpha is None else alpha,
            top_k=fusion_top_k,
        )
        if self.reranker is not None:
            return await self.reranker.arerank(query, fused, top_k=final_top_k)
        return fused


def fused_result_to_document(result: FusedResult) -> Document:
    """Convert a :class:`FusedResult` into a LangChain ``Document``."""
    metadata = dict(result.payload)
    text = str(metadata.get("text", ""))
    metadata["point_id"] = result.point_id
    metadata["hybrid_score"] = result.hybrid_score
    metadata["retrieval_score"] = (
        result.rerank_score if result.rerank_score is not None else result.hybrid_score
    )
    metadata["dense_score"] = result.dense_score
    metadata["sparse_score"] = result.sparse_score
    if result.rerank_score is not None:
        metadata["rerank_score"] = result.rerank_score
    return Document(page_content=text, metadata=metadata)


class LangChainHybridRetriever(BaseRetriever):
    """Thin LangChain ``BaseRetriever`` wrapper around :class:`HybridRetriever`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    retriever: Any
    workspace_id: str
    document_ids: list[str] | None = None
    top_k: int | None = None
    alpha: float | None = None

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun | None = None,
    ) -> list[Document]:
        results = asyncio.run(
            self.retriever.aretrieve(
                query,
                workspace_id=self.workspace_id,
                document_ids=self.document_ids,
                top_k=self.top_k,
                alpha=self.alpha,
            )
        )
        return [fused_result_to_document(item) for item in results]

    async def _aget_relevant_documents(
        self,
        query: str,
        *,
        run_manager: AsyncCallbackManagerForRetrieverRun | None = None,
    ) -> list[Document]:
        results = await self.retriever.aretrieve(
            query,
            workspace_id=self.workspace_id,
            document_ids=self.document_ids,
            top_k=self.top_k,
            alpha=self.alpha,
        )
        return [fused_result_to_document(item) for item in results]
