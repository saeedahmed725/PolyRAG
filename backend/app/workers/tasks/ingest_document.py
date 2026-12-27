"""ARQ task entrypoint for asynchronous document ingestion."""

from __future__ import annotations

import uuid
from typing import Any

from app.services.ingestion_service import ingest_document


async def ingest_document_task(ctx: dict[str, Any], document_id: str) -> dict[str, Any]:
    """Run :func:`ingest_document` inside an ARQ worker context."""
    doc = await ingest_document(
        uuid.UUID(document_id),
        session_factory=ctx["session_factory"],
        qdrant_manager=ctx["qdrant_manager"],
        embedder=ctx["embedder"],
        settings=ctx.get("settings"),
    )
    return {
        "document_id": document_id,
        "status": doc.status,
        "chunk_count": doc.chunk_count,
    }
