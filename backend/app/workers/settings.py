"""ARQ worker settings and resource lifecycle hooks."""

from __future__ import annotations

import asyncio
import sys
from typing import Any

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.database.postgres import DatabaseManager
from app.database.qdrant import QdrantVectorStoreManager
from app.embeddings.client import build_embedder
from app.workers.tasks.ingest_document import ingest_document_task


def parse_redis_settings(redis_url: str) -> RedisSettings:
    """Build ARQ ``RedisSettings`` from a Redis DSN string."""
    return RedisSettings.from_dsn(redis_url)


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize shared DB, Qdrant, and BGE-M3 resources for the worker."""
    settings = get_settings()
    db_manager = DatabaseManager.from_settings(settings)
    qdrant_manager = QdrantVectorStoreManager.from_settings(settings)
    await qdrant_manager.ensure_collection()
    ctx["settings"] = settings
    ctx["db_manager"] = db_manager
    ctx["session_factory"] = db_manager.session_factory
    ctx["qdrant_manager"] = qdrant_manager
    ctx["embedder"] = build_embedder(settings)


async def shutdown(ctx: dict[str, Any]) -> None:
    """Gracefully close worker DB, embedder client, and Qdrant connections."""
    embedder = ctx.get("embedder")
    if embedder is not None and hasattr(embedder, "aclose"):
        await embedder.aclose()
    qdrant_manager = ctx.get("qdrant_manager")
    if qdrant_manager is not None:
        await qdrant_manager.close()
    db_manager = ctx.get("db_manager")
    if db_manager is not None:
        await db_manager.dispose()


class WorkerSettings:
    """ARQ worker configuration."""

    functions = (ingest_document_task,)
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = parse_redis_settings(get_settings().redis_url)
    max_jobs = 2
    job_timeout = 600
    max_tries = 3
