"""Async Qdrant collection and vector storage manager.

Uses named vectors (``dense`` 1024-d cosine + ``sparse`` BGE-M3 learned weights
with ``Modifier.NONE``) and deterministic UUIDv5 point IDs so re-ingesting a
document never duplicates vectors.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from langchain_core.documents import Document
from qdrant_client import AsyncQdrantClient, models

from app.core.config import Settings, get_settings
from app.embeddings.bge_m3 import EmbeddingOutput

DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"
DENSE_VECTOR_SIZE = 1024
_POINT_ID_NAMESPACE = uuid.UUID("7f3b8c2a-4d1e-4b9a-9c5f-2e8a1d6b3c4e")


def deterministic_point_id(
    document_id: str | None,
    chunk_index: int | None,
    fallback_chunk_id: str | None = None,
) -> str:
    """Return a stable UUID point ID for ``(document_id, chunk_index)``."""
    if document_id and chunk_index is not None:
        return str(uuid.uuid5(_POINT_ID_NAMESPACE, f"{document_id}:{chunk_index}"))
    if fallback_chunk_id:
        try:
            return str(uuid.UUID(str(fallback_chunk_id)))
        except ValueError:
            pass
    return str(uuid.uuid4())


def build_workspace_filter(
    workspace_id: str,
    document_ids: Sequence[str] | None = None,
) -> models.Filter:
    """Build a mandatory workspace filter (and optional document ID filter)."""
    if not workspace_id or not workspace_id.strip():
        raise ValueError("workspace_id is required for Qdrant vector filtering")
    must: list[models.Condition] = [
        models.FieldCondition(
            key="workspace_id",
            match=models.MatchValue(value=workspace_id),
        )
    ]
    if document_ids:
        must.append(
            models.FieldCondition(
                key="document_id",
                match=models.MatchAny(any=list(document_ids)),
            )
        )
    return models.Filter(must=must)


class QdrantVectorStoreManager:
    """Manages PolyRAG's Qdrant collection, upserts, and deletions."""

    def __init__(
        self,
        client: AsyncQdrantClient,
        collection_name: str = "polyrag_chunks",
    ) -> None:
        self.client = client
        self.collection_name = collection_name

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> QdrantVectorStoreManager:
        cfg = settings or get_settings()
        client = AsyncQdrantClient(url=cfg.qdrant_url, api_key=cfg.qdrant_api_key)
        return cls(client=client, collection_name=cfg.qdrant_collection)

    async def ensure_collection(self) -> None:
        """Create the hybrid collection and payload indexes if they do not exist."""
        exists = await self.client.collection_exists(self.collection_name)
        if not exists:
            await self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config={
                    DENSE_VECTOR_NAME: models.VectorParams(
                        size=DENSE_VECTOR_SIZE,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    SPARSE_VECTOR_NAME: models.SparseVectorParams(
                        modifier=models.Modifier.NONE,
                    )
                },
            )
        for field_name in ("workspace_id", "document_id"):
            try:
                await self.client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            except (NotImplementedError, ValueError):
                # Local in-memory Qdrant does not require/support payload indexes.
                pass

    async def upsert_chunks(
        self,
        chunks: Sequence[Document],
        embeddings: Sequence[EmbeddingOutput],
        *,
        replace_document_id: str | None = None,
        batch_size: int = 100,
    ) -> int:
        """Upsert chunk vectors and metadata idempotently.

        When ``replace_document_id`` is provided, existing points for that
        document are deleted first so retries with fewer chunks leave no stale
        vectors behind.
        """
        if len(chunks) != len(embeddings):
            raise ValueError(
                f"chunks and embeddings length mismatch: {len(chunks)} != {len(embeddings)}"
            )
        if replace_document_id:
            await self.delete_document_chunks(replace_document_id)
        if not chunks:
            return 0

        points: list[models.PointStruct] = []
        for chunk, emb in zip(chunks, embeddings, strict=True):
            meta = dict(chunk.metadata)
            point_id = deterministic_point_id(
                document_id=meta.get("document_id"),
                chunk_index=meta.get("chunk_index"),
                fallback_chunk_id=meta.get("chunk_id"),
            )
            payload = {**meta, "text": chunk.page_content}
            points.append(
                models.PointStruct(
                    id=point_id,
                    vector={
                        DENSE_VECTOR_NAME: emb.dense,
                        SPARSE_VECTOR_NAME: models.SparseVector(
                            indices=emb.sparse.indices,
                            values=emb.sparse.values,
                        ),
                    },
                    payload=payload,
                )
            )

        for start in range(0, len(points), batch_size):
            await self.client.upsert(
                collection_name=self.collection_name,
                points=points[start : start + batch_size],
                wait=True,
            )
        return len(points)

    async def delete_document_chunks(
        self,
        document_id: str,
        *,
        workspace_id: str | None = None,
    ) -> None:
        """Delete all vectors belonging to ``document_id``."""
        must: list[models.Condition] = [
            models.FieldCondition(
                key="document_id",
                match=models.MatchValue(value=document_id),
            )
        ]
        if workspace_id:
            must.append(
                models.FieldCondition(
                    key="workspace_id",
                    match=models.MatchValue(value=workspace_id),
                )
            )
        await self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(filter=models.Filter(must=must)),
            wait=True,
        )

    async def close(self) -> None:
        """Close the underlying async Qdrant client."""
        await self.client.close()
