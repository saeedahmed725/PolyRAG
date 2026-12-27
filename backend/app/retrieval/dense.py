"""Dense vector search against Qdrant."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from qdrant_client import AsyncQdrantClient, models

from app.database.qdrant import DENSE_VECTOR_NAME, SPARSE_VECTOR_NAME
from app.embeddings.bge_m3 import SparseVectorData


@dataclass(frozen=True)
class CandidateHit:
    """Single candidate returned by dense or sparse Qdrant search."""

    point_id: str
    score: float
    payload: dict[str, Any]
    dense_vector: list[float] | None = None
    sparse_vector: SparseVectorData | None = None


def extract_vectors(raw_vector: Any) -> tuple[list[float] | None, SparseVectorData | None]:
    """Extract named ``dense`` and ``sparse`` vectors from a Qdrant point."""
    if not isinstance(raw_vector, dict):
        return None, None
    dense_raw = raw_vector.get(DENSE_VECTOR_NAME)
    dense_vec: list[float] | None = None
    if dense_raw is not None:
        dense_vec = [float(x) for x in dense_raw]

    sparse_raw = raw_vector.get(SPARSE_VECTOR_NAME)
    sparse_vec: SparseVectorData | None = None
    if isinstance(sparse_raw, models.SparseVector):
        sparse_vec = SparseVectorData(
            indices=[int(i) for i in sparse_raw.indices],
            values=[float(v) for v in sparse_raw.values],
        )
    elif isinstance(sparse_raw, dict) and "indices" in sparse_raw and "values" in sparse_raw:
        sparse_vec = SparseVectorData(
            indices=[int(i) for i in sparse_raw["indices"]],
            values=[float(v) for v in sparse_raw["values"]],
        )
    return dense_vec, sparse_vec


def points_to_hits(points: Sequence[Any]) -> list[CandidateHit]:
    """Convert Qdrant ``ScoredPoint`` objects into :class:`CandidateHit` instances."""
    hits: list[CandidateHit] = []
    for point in points:
        dense_vec, sparse_vec = extract_vectors(point.vector)
        hits.append(
            CandidateHit(
                point_id=str(point.id),
                score=float(point.score),
                payload=dict(point.payload or {}),
                dense_vector=dense_vec,
                sparse_vector=sparse_vec,
            )
        )
    return hits


async def search_dense(
    client: AsyncQdrantClient,
    collection_name: str,
    query_vector: Sequence[float],
    *,
    query_filter: models.Filter,
    limit: int,
    with_vectors: bool = True,
) -> list[CandidateHit]:
    """Search Qdrant using the named dense vector."""
    if not query_vector or limit <= 0:
        return []
    response = await client.query_points(
        collection_name=collection_name,
        query=list(query_vector),
        using=DENSE_VECTOR_NAME,
        query_filter=query_filter,
        limit=limit,
        with_payload=True,
        with_vectors=with_vectors,
    )
    return points_to_hits(response.points)
