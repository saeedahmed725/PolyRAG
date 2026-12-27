"""Raw weighted score fusion for BGE-M3 dense + sparse hybrid retrieval.

Matches the MLQA-validated baseline:
    S_hybrid = alpha * S_dense + (1 - alpha) * S_sparse

Candidates present in only one top-K list are NOT assigned a zero score;
instead their missing score is computed locally from the vector returned by
Qdrant (PRD §11.2).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.embeddings.bge_m3 import SparseVectorData
from app.retrieval.dense import CandidateHit


@dataclass(frozen=True)
class FusedResult:
    """Single fused retrieval result with component scores preserved."""

    point_id: str
    hybrid_score: float
    dense_score: float
    sparse_score: float
    payload: dict[str, Any]
    rerank_score: float | None = None


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Return cosine similarity between two dense vectors (0.0 on zero norm)."""
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    norm_a = float(np.linalg.norm(va))
    norm_b = float(np.linalg.norm(vb))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(np.dot(va, vb) / (norm_a * norm_b))


def sparse_dot_product(a: SparseVectorData, b: SparseVectorData) -> float:
    """Return inner product between two sparse vectors over shared token IDs."""
    if not a.indices or not b.indices:
        return 0.0
    weights_a = dict(zip(a.indices, a.values, strict=True))
    total = 0.0
    for idx, val in zip(b.indices, b.values, strict=True):
        w = weights_a.get(idx)
        if w is not None:
            total += w * val
    return float(total)


def fuse_raw_hybrid(
    dense_hits: Sequence[CandidateHit],
    sparse_hits: Sequence[CandidateHit],
    *,
    query_dense: Sequence[float],
    query_sparse: SparseVectorData,
    alpha: float = 0.5,
    top_k: int = 10,
) -> list[FusedResult]:
    """Fuse dense and sparse candidate hits with raw weighted scoring."""
    if not 0.0 <= alpha <= 1.0:
        raise ValueError(f"alpha must be in [0.0, 1.0], got {alpha}")
    if top_k <= 0:
        raise ValueError(f"top_k must be greater than 0, got {top_k}")

    dense_by_id = {hit.point_id: hit for hit in dense_hits}
    sparse_by_id = {hit.point_id: hit for hit in sparse_hits}
    all_ids = set(dense_by_id) | set(sparse_by_id)

    results: list[FusedResult] = []
    for point_id in all_ids:
        dense_hit = dense_by_id.get(point_id)
        sparse_hit = sparse_by_id.get(point_id)
        source_hit = dense_hit if dense_hit is not None else sparse_hit
        assert source_hit is not None

        if dense_hit is not None:
            dense_score = dense_hit.score
        elif sparse_hit is not None and sparse_hit.dense_vector is not None:
            dense_score = cosine_similarity(query_dense, sparse_hit.dense_vector)
        else:
            dense_score = 0.0

        if sparse_hit is not None:
            sparse_score = sparse_hit.score
        elif dense_hit is not None and dense_hit.sparse_vector is not None:
            sparse_score = sparse_dot_product(query_sparse, dense_hit.sparse_vector)
        else:
            sparse_score = 0.0

        hybrid_score = alpha * dense_score + (1.0 - alpha) * sparse_score
        results.append(
            FusedResult(
                point_id=point_id,
                hybrid_score=hybrid_score,
                dense_score=dense_score,
                sparse_score=sparse_score,
                payload=source_hit.payload,
            )
        )

    results.sort(key=lambda item: (-item.hybrid_score, -item.dense_score, item.point_id))
    return results[:top_k]
