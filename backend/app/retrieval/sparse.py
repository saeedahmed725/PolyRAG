"""Sparse (learned lexical) vector search against Qdrant."""

from __future__ import annotations

from qdrant_client import AsyncQdrantClient, models

from app.database.qdrant import SPARSE_VECTOR_NAME
from app.embeddings.bge_m3 import SparseVectorData
from app.retrieval.dense import CandidateHit, points_to_hits


async def search_sparse(
    client: AsyncQdrantClient,
    collection_name: str,
    query_sparse: SparseVectorData,
    *,
    query_filter: models.Filter,
    limit: int,
    with_vectors: bool = True,
) -> list[CandidateHit]:
    """Search Qdrant using the named BGE-M3 sparse vector."""
    if not query_sparse.indices or limit <= 0:
        return []
    response = await client.query_points(
        collection_name=collection_name,
        query=models.SparseVector(
            indices=query_sparse.indices,
            values=query_sparse.values,
        ),
        using=SPARSE_VECTOR_NAME,
        query_filter=query_filter,
        limit=limit,
        with_payload=True,
        with_vectors=with_vectors,
    )
    return points_to_hits(response.points)
