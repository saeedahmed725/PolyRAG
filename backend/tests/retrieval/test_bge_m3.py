from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import pytest

from app.core.config import Settings
from app.embeddings.bge_m3 import BGEM3Embedder, SparseVectorData, lexical_weights_to_sparse


def test_lexical_weights_to_sparse_sorts_casts_and_filters() -> None:
    weights = {"42": 0.5, "7": 1.2, 10: 0.0, "3": -0.1, "19": 0.25}
    sparse = lexical_weights_to_sparse(weights)
    assert sparse == SparseVectorData(indices=[7, 19, 42], values=[1.2, 0.25, 0.5])


def test_lexical_weights_to_sparse_empty() -> None:
    assert lexical_weights_to_sparse({}) == SparseVectorData(indices=[], values=[])
    assert lexical_weights_to_sparse({"1": 0.0, "2": -0.5}) == SparseVectorData(
        indices=[], values=[]
    )


def test_bge_m3_embedder_single_pass_encode() -> None:
    fake_model = MagicMock()
    fake_model.encode.return_value = {
        "dense_vecs": np.array([[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]], dtype=np.float32),
        "lexical_weights": [{"10": 0.8, "2": 0.4}, {"5": 1.0}],
    }
    settings = Settings(embedding_batch_size=4, doc_max_len=512)
    embedder = BGEM3Embedder(settings=settings, model=fake_model)

    outputs = embedder.encode(["hello", "world"])

    fake_model.encode.assert_called_once_with(
        ["hello", "world"],
        batch_size=4,
        max_length=512,
        return_dense=True,
        return_sparse=True,
        return_colbert_vecs=False,
    )
    assert len(outputs) == 2
    assert outputs[0].dense == pytest.approx([0.1, 0.2, 0.3])
    assert outputs[0].sparse == SparseVectorData(indices=[2, 10], values=[0.4, 0.8])
    assert outputs[1].sparse == SparseVectorData(indices=[5], values=[1.0])


def test_bge_m3_embedder_empty_input() -> None:
    fake_model = MagicMock()
    embedder = BGEM3Embedder(model=fake_model)
    assert embedder.encode([]) == []
    fake_model.encode.assert_not_called()


@pytest.mark.asyncio
async def test_bge_m3_embedder_async_query() -> None:
    fake_model = MagicMock()
    fake_model.encode.return_value = {
        "dense_vecs": np.array([[1.0, 0.0]], dtype=np.float32),
        "lexical_weights": [{"99": 0.7}],
    }
    embedder = BGEM3Embedder(model=fake_model)
    output = await embedder.aencode_query("ما هي سياسة الإجازات؟")
    assert output.dense == pytest.approx([1.0, 0.0])
    assert output.sparse == SparseVectorData(indices=[99], values=[0.7])
