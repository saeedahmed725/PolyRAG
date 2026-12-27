"""Dedicated singleton FastAPI microservice serving BGE-M3 dense+sparse embeddings."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.embeddings.bge_m3 import BGEM3Embedder, Embedder
from app.ingestion.chunking.tokens import MODEL_ID


class EmbedRequest(BaseModel):
    texts: list[str] = Field(default_factory=list)
    batch_size: int | None = Field(default=None, gt=0)
    max_length: int | None = Field(default=None, gt=0)


class SparseVectorPayload(BaseModel):
    indices: list[int]
    values: list[float]


class EmbeddingItemPayload(BaseModel):
    dense: list[float]
    sparse: SparseVectorPayload


class EmbedResponse(BaseModel):
    embeddings: list[EmbeddingItemPayload]


def create_embedding_app(*, embedder: Embedder | None = None) -> FastAPI:
    """Create the BGE-M3 embedding microservice app."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app_logger = logging.getLogger("app")
        if not app_logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(
                logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
            )
            app_logger.addHandler(handler)
        app_logger.setLevel(logging.INFO)

        if embedder is not None:
            app.state.embedder = embedder
        else:
            instance = BGEM3Embedder(settings=get_settings())
            await asyncio.to_thread(instance._get_model)
            app.state.embedder = instance
        yield

    app = FastAPI(
        title="PolyRAG Embedding Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "model": MODEL_ID}

    @app.post("/embed", response_model=EmbedResponse, tags=["embeddings"])
    async def embed(payload: EmbedRequest) -> EmbedResponse:
        if not payload.texts:
            return EmbedResponse(embeddings=[])
        active_embedder: Any = app.state.embedder
        outputs = await active_embedder.aencode(
            payload.texts,
            batch_size=payload.batch_size,
            max_length=payload.max_length,
        )
        return EmbedResponse(
            embeddings=[
                EmbeddingItemPayload(
                    dense=out.dense,
                    sparse=SparseVectorPayload(
                        indices=out.sparse.indices,
                        values=out.sparse.values,
                    ),
                )
                for out in outputs
            ]
        )

    return app


app = create_embedding_app()
