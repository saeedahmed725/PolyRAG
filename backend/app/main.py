"""FastAPI application factory and production lifespan wiring."""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from arq import create_pool
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, chat, documents, workspaces
from app.core.config import get_settings
from app.database.langgraph import LangGraphPersistence
from app.database.postgres import DatabaseManager
from app.database.qdrant import QdrantVectorStoreManager
from app.embeddings.client import build_embedder
from app.rag.observability import init_langfuse, shutdown_langfuse
from app.retrieval.retriever import HybridRetriever
from app.workers.settings import parse_redis_settings


@asynccontextmanager
async def default_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize and tear down all production PolyRAG backend services."""
    app_logger = logging.getLogger("app")
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
        app_logger.addHandler(handler)
    app_logger.setLevel(logging.INFO)
    settings = get_settings()
    db_manager = DatabaseManager.from_settings(settings)
    qdrant_manager = QdrantVectorStoreManager.from_settings(settings)
    await qdrant_manager.ensure_collection()
    langgraph = LangGraphPersistence.from_settings(settings)
    await langgraph.startup()
    arq_pool = await create_pool(parse_redis_settings(settings.redis_url))
    embedder = build_embedder(settings)
    retriever = HybridRetriever.from_settings(
        settings,
        client=qdrant_manager.client,
        embedder=embedder,
    )
    init_langfuse(settings)

    app.state.settings = settings
    app.state.db_manager = db_manager
    app.state.qdrant_manager = qdrant_manager
    app.state.checkpointer = langgraph.checkpointer
    app.state.store = langgraph.store
    app.state.arq_pool = arq_pool
    app.state.redis = arq_pool
    app.state.embedder = embedder
    app.state.retriever = retriever
    app.state.llm_model = None
    try:
        yield
    finally:
        shutdown_langfuse()
        if hasattr(embedder, "aclose"):
            await embedder.aclose()
        await arq_pool.aclose()
        await langgraph.shutdown()
        await qdrant_manager.close()
        await db_manager.dispose()


def create_app(*, lifespan: Any = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="PolyRAG API",
        version="0.1.0",
        lifespan=lifespan or default_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    api_prefix = "/api/v1"
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(workspaces.router, prefix=api_prefix)
    app.include_router(documents.router, prefix=api_prefix)
    app.include_router(chat.router, prefix=api_prefix)
    return app


app = create_app()
