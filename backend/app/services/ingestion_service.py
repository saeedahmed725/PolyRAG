"""Queue-independent document ingestion service.

Orchestrates parsing, quality assessment, chunking, BGE-M3 embedding, Qdrant
indexing, and PostgreSQL state updates. Can be called directly by ARQ workers,
tests, or CLI tools without depending on any task queue implementation.
"""

from __future__ import annotations

import asyncio
import gc
import uuid

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.helpers import is_http_url
from app.database.qdrant import QdrantVectorStoreManager, deterministic_point_id
from app.embeddings.bge_m3 import Embedder
from app.ingestion.chunking import ChunkingConfig, chunk_documents
from app.ingestion.parsers.base import SourceInput
from app.ingestion.parsers.errors import IngestionError, NeedsOCR
from app.ingestion.pipeline import load_source_report
from app.ingestion.quality import QualityPolicy, enforce_quality
from app.models import Chunk, Document, DocumentStatus, ProcessingStage


async def _update_document_state(
    session_factory: async_sessionmaker[AsyncSession],
    document_id: uuid.UUID,
    *,
    status: DocumentStatus,
    stage: ProcessingStage,
    error_message: str | None = None,
) -> Document:
    async with session_factory() as session:
        doc = await session.get(Document, document_id)
        if doc is None:
            raise LookupError(f"document not found: {document_id}")
        doc.status = status.value
        doc.processing_stage = stage.value
        doc.error_message = error_message
        await session.commit()
        await session.refresh(doc)
        return doc


async def ingest_document(
    document_id: uuid.UUID,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    qdrant_manager: QdrantVectorStoreManager,
    embedder: Embedder,
    settings: Settings | None = None,
) -> Document:
    """Process a single document from file path to indexed Qdrant/DB chunks.

    - ``NeedsOCR`` marks the document ``needs_ocr`` and returns without raising
      so the queue does not waste retries.
    - Other ``IngestionError`` subclasses mark ``failed`` and return without
      raising (non-transient content/validation failures).
    - Unexpected exceptions mark ``failed`` and re-raise so ARQ retries.
    """
    cfg = settings or get_settings()
    doc = await _update_document_state(
        session_factory,
        document_id,
        status=DocumentStatus.PROCESSING,
        stage=ProcessingStage.PARSING,
        error_message=None,
    )
    doc_id_str = str(doc.id)
    workspace_id_str = str(doc.workspace_id)

    try:
        from_url = is_http_url(doc.file_path)
        source_input = (
            SourceInput.from_url(doc.file_path)
            if from_url
            else SourceInput.from_path(doc.file_path)
        )
        result = await asyncio.to_thread(
            load_source_report,
            source_input,
            cfg,
        )

        effective_file_name = doc.file_name
        detected_file_type = doc.file_type
        computed_size = doc.file_size
        if from_url and result.documents:
            first_meta = result.documents[0].metadata
            effective_file_name = str(
                first_meta.get("title") or first_meta.get("file_name") or doc.file_name
            )[:512]
            detected_file_type = str(first_meta.get("file_type") or doc.file_type)[:32]
            computed_size = sum(len(d.page_content.encode("utf-8")) for d in result.documents)

        await _update_document_state(
            session_factory,
            document_id,
            status=DocumentStatus.PROCESSING,
            stage=ProcessingStage.QUALITY_CHECK,
        )
        enforce_quality(result.quality, QualityPolicy.DEFAULT)
        detected_language = "+".join(result.quality.language) or None

        await _update_document_state(
            session_factory,
            document_id,
            status=DocumentStatus.PROCESSING,
            stage=ProcessingStage.CHUNKING,
        )
        chunks = await asyncio.to_thread(
            chunk_documents,
            result.documents,
            page_spans=result.page_spans,
            config=ChunkingConfig.from_settings(cfg),
            document_id=doc_id_str,
            workspace_id=workspace_id_str,
        )
        # Preserve the original uploaded filename (or resolved URL title).
        for chunk in chunks:
            chunk.metadata["file_name"] = effective_file_name

        # Release transient Docling parse buffers before embedding.
        del result
        gc.collect()

        await _update_document_state(
            session_factory,
            document_id,
            status=DocumentStatus.PROCESSING,
            stage=ProcessingStage.EMBEDDING,
        )
        embeddings = await embedder.aencode([chunk.page_content for chunk in chunks])

        await _update_document_state(
            session_factory,
            document_id,
            status=DocumentStatus.PROCESSING,
            stage=ProcessingStage.INDEXING,
        )
        await qdrant_manager.ensure_collection()
        await qdrant_manager.upsert_chunks(
            chunks,
            embeddings,
            replace_document_id=doc_id_str,
        )

        async with session_factory() as session:
            db_doc = await session.get(Document, document_id)
            if db_doc is None:
                raise LookupError(f"document not found: {document_id}")
            await session.execute(delete(Chunk).where(Chunk.document_id == document_id))
            for chunk in chunks:
                meta = chunk.metadata
                chunk_index = int(meta["chunk_index"])
                vector_id = deterministic_point_id(
                    document_id=doc_id_str,
                    chunk_index=chunk_index,
                    fallback_chunk_id=meta.get("chunk_id"),
                )
                session.add(
                    Chunk(
                        document_id=document_id,
                        chunk_index=chunk_index,
                        text=chunk.page_content,
                        page_start=meta.get("page_start"),
                        page_end=meta.get("page_end"),
                        section=meta.get("section"),
                        language=meta.get("language"),
                        vector_id=vector_id,
                    )
                )
            if from_url:
                db_doc.file_name = effective_file_name
                db_doc.file_type = detected_file_type
                if db_doc.file_size == 0:
                    db_doc.file_size = computed_size
            db_doc.chunk_count = len(chunks)
            db_doc.detected_language = detected_language
            db_doc.status = DocumentStatus.READY.value
            db_doc.processing_stage = ProcessingStage.COMPLETED.value
            db_doc.error_message = None
            await session.commit()
            await session.refresh(db_doc)
            return db_doc
    except NeedsOCR as exc:
        return await _update_document_state(
            session_factory,
            document_id,
            status=DocumentStatus.NEEDS_OCR,
            stage=ProcessingStage.FAILED,
            error_message=str(exc),
        )
    except IngestionError as exc:
        return await _update_document_state(
            session_factory,
            document_id,
            status=DocumentStatus.FAILED,
            stage=ProcessingStage.FAILED,
            error_message=str(exc),
        )
    except Exception as exc:
        await _update_document_state(
            session_factory,
            document_id,
            status=DocumentStatus.FAILED,
            stage=ProcessingStage.FAILED,
            error_message=str(exc),
        )
        raise
