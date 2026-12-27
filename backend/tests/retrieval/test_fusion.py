from __future__ import annotations

import pytest

from app.embeddings.bge_m3 import SparseVectorData
from app.retrieval.dense import CandidateHit
from app.retrieval.fusion import cosine_similarity, fuse_raw_hybrid, sparse_dot_product


def test_cosine_similarity_and_zero_norm() -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_sparse_dot_product() -> None:
    a = SparseVectorData(indices=[1, 3, 5], values=[0.5, 2.0, 1.0])
    b = SparseVectorData(indices=[2, 3, 5], values=[4.0, 1.5, 3.0])
    assert sparse_dot_product(a, b) == pytest.approx(2.0 * 1.5 + 1.0 * 3.0)


def test_fuse_raw_hybrid_computes_missing_scores_instead_of_zeroing() -> None:
    query_dense = [1.0, 0.0]
    query_sparse = SparseVectorData(indices=[10], values=[2.0])

    # "d_only" is missing from sparse_hits, but has sparse_vector [10: 0.5] -> dot = 1.0.
    dense_hits = [
        CandidateHit(
            point_id="d_only",
            score=0.8,
            payload={"text": "dense only"},
            dense_vector=[0.8, 0.6],
            sparse_vector=SparseVectorData(indices=[10], values=[0.5]),
        )
    ]
    # "s_only" is missing from dense_hits, but has dense_vector [1.0, 0.0] -> cosine = 1.0.
    sparse_hits = [
        CandidateHit(
            point_id="s_only",
            score=0.4,
            payload={"text": "sparse only"},
            dense_vector=[1.0, 0.0],
            sparse_vector=SparseVectorData(indices=[10], values=[0.2]),
        )
    ]

    results = fuse_raw_hybrid(
        dense_hits,
        sparse_hits,
        query_dense=query_dense,
        query_sparse=query_sparse,
        alpha=0.5,
        top_k=10,
    )
    by_id = {r.point_id: r for r in results}
    assert by_id["d_only"].dense_score == pytest.approx(0.8)
    assert by_id["d_only"].sparse_score == pytest.approx(1.0)
    assert by_id["d_only"].hybrid_score == pytest.approx(0.9)

    assert by_id["s_only"].dense_score == pytest.approx(1.0)
    assert by_id["s_only"].sparse_score == pytest.approx(0.4)
    assert by_id["s_only"].hybrid_score == pytest.approx(0.7)

    assert [r.point_id for r in results] == ["d_only", "s_only"]


def test_fuse_raw_hybrid_cross_lingual_zero_sparse() -> None:
    dense_hits = [
        CandidateHit(point_id="a", score=0.9, payload={"text": "a"}),
        CandidateHit(point_id="b", score=0.6, payload={"text": "b"}),
    ]
    results = fuse_raw_hybrid(
        dense_hits,
        [],
        query_dense=[1.0, 0.0],
        query_sparse=SparseVectorData(indices=[], values=[]),
        alpha=0.5,
        top_k=1,
    )
    assert len(results) == 1
    assert results[0].point_id == "a"
    assert results[0].sparse_score == 0.0
    assert results[0].hybrid_score == pytest.approx(0.45)


def test_fuse_raw_hybrid_validation_errors() -> None:
    with pytest.raises(ValueError, match="alpha"):
        fuse_raw_hybrid(
            [],
            [],
            query_dense=[],
            query_sparse=SparseVectorData([], []),
            alpha=1.5,
        )
    with pytest.raises(ValueError, match="top_k"):
        fuse_raw_hybrid(
            [],
            [],
            query_dense=[],
            query_sparse=SparseVectorData([], []),
            top_k=0,
        )
