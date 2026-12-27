from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from qdrant_client import AsyncQdrantClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.database.postgres import create_session_factory
from app.database.qdrant import DENSE_VECTOR_SIZE, QdrantVectorStoreManager
from app.embeddings.bge_m3 import EmbeddingOutput, SparseVectorData
from app.ingestion.parsers.errors import NeedsOCR
from app.models import Base, Chunk, Document, DocumentStatus, ProcessingStage, User, Workspace
from app.services.ingestion_service import ingest_document
from app.workers.settings import parse_redis_settings
from app.workers.tasks.ingest_document import ingest_document_task

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "ingestion" / "fixtures"


class _FakeEmbedder:
    def _make(self) -> EmbeddingOutput:
        vec = [0.0] * DENSE_VECTOR_SIZE
        vec[0] = 1.0
        return EmbeddingOutput(dense=vec, sparse=SparseVectorData(indices=[1], values=[0.5]))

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


async def _setup_db_and_doc(file_path: Path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        user = User(email="bob@example.com", password_hash="hashed")
        ws = Workspace(owner=user, name="Work")
        doc = Document(
            workspace=ws,
            file_name=file_path.name,
            file_type=file_path.suffix.lstrip(".") or "md",
            file_path=str(file_path),
            file_size=100,
            content_hash="hash-1",
        )
        session.add_all([user, ws, doc])
        await session.commit()
        doc_id = doc.id
    return engine, session_factory, doc_id


@pytest.mark.asyncio
async def test_ingest_document_task_happy_path_and_idempotent_retry() -> None:
    sample_md = FIXTURES_DIR / "sample.md"
    engine, session_factory, doc_id = await _setup_db_and_doc(sample_md)
    client = AsyncQdrantClient(":memory:")
    qdrant_manager = QdrantVectorStoreManager(client=client, collection_name="worker_test")
    embedder = _FakeEmbedder()
    try:
        ctx = {
            "session_factory": session_factory,
            "qdrant_manager": qdrant_manager,
            "embedder": embedder,
        }
        result1 = await ingest_document_task(ctx, str(doc_id))
        assert result1["status"] == DocumentStatus.READY.value
        assert result1["chunk_count"] > 0

        # Running again must be idempotent (0 duplicate DB rows, 0 duplicate Qdrant vectors).
        result2 = await ingest_document_task(ctx, str(doc_id))
        assert result2["status"] == DocumentStatus.READY.value
        assert result2["chunk_count"] == result1["chunk_count"]

        async with session_factory() as session:
            chunks = (await session.execute(select(Chunk))).scalars().all()
            assert len(chunks) == result1["chunk_count"]
        qdrant_count = (await client.count("worker_test", exact=True)).count
        assert qdrant_count == result1["chunk_count"]
    finally:
        await qdrant_manager.close()
        await engine.dispose()


@pytest.mark.asyncio
async def test_ingest_document_needs_ocr_does_not_raise() -> None:
    engine, session_factory, doc_id = await _setup_db_and_doc(Path("scanned.pdf"))
    client = AsyncQdrantClient(":memory:")
    qdrant_manager = QdrantVectorStoreManager(client=client, collection_name="worker_ocr")
    try:
        with patch(
            "app.services.ingestion_service.load_source_report",
            side_effect=NeedsOCR("scanned PDF"),
        ):
            doc = await ingest_document(
                doc_id,
                session_factory=session_factory,
                qdrant_manager=qdrant_manager,
                embedder=_FakeEmbedder(),
            )
        assert doc.status == DocumentStatus.NEEDS_OCR.value
        assert doc.processing_stage == ProcessingStage.FAILED.value
        assert doc.error_message is not None
    finally:
        await qdrant_manager.close()
        await engine.dispose()


@pytest.mark.asyncio
async def test_ingest_document_missing_file_marks_failed_without_raising() -> None:
    engine, session_factory, doc_id = await _setup_db_and_doc(
        Path("E:/does-not-exist/missing.md")
    )
    client = AsyncQdrantClient(":memory:")
    qdrant_manager = QdrantVectorStoreManager(client=client, collection_name="worker_missing")
    try:
        doc = await ingest_document(
            doc_id,
            session_factory=session_factory,
            qdrant_manager=qdrant_manager,
            embedder=_FakeEmbedder(),
        )
        assert doc.status == DocumentStatus.FAILED.value
        assert doc.error_message is not None
    finally:
        await qdrant_manager.close()
        await engine.dispose()


@pytest.mark.asyncio
async def test_ingest_document_transient_error_marks_failed_and_reraises() -> None:
    sample_md = FIXTURES_DIR / "sample.md"
    engine, session_factory, doc_id = await _setup_db_and_doc(sample_md)
    client = AsyncQdrantClient(":memory:")
    qdrant_manager = QdrantVectorStoreManager(client=client, collection_name="worker_err")
    try:
        with (
            patch.object(
                qdrant_manager,
                "upsert_chunks",
                new=AsyncMock(side_effect=RuntimeError("qdrant unavailable")),
            ),
            pytest.raises(RuntimeError, match="qdrant unavailable"),
        ):
            await ingest_document(
                doc_id,
                session_factory=session_factory,
                qdrant_manager=qdrant_manager,
                embedder=_FakeEmbedder(),
            )
        async with session_factory() as session:
            doc = await session.get(Document, doc_id)
            assert doc is not None
            assert doc.status == DocumentStatus.FAILED.value
            assert "qdrant unavailable" in (doc.error_message or "")
    finally:
        await qdrant_manager.close()
        await engine.dispose()


def test_parse_redis_settings() -> None:
    rs = parse_redis_settings("redis://localhost:6379/2")
    assert rs.host == "localhost"
    assert rs.port == 6379
    assert rs.database == 2
