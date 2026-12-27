"""Shared-pool PostgreSQL persistence for LangGraph Checkpointer and Store.

Both ``AsyncPostgresSaver`` (thread-scoped checkpoints) and
``AsyncPostgresStore`` (cross-thread long-term memory) share a single
``psycopg_pool.AsyncConnectionPool`` configured with ``autocommit=True``,
``prepare_threshold=0``, and ``row_factory=dict_row`` per LangGraph docs.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres import AsyncPostgresStore
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.config import Settings, get_settings


def to_psycopg_conninfo(database_url: str) -> str:
    """Normalize a SQLAlchemy Postgres URL into a ``psycopg`` conninfo string."""
    for prefix in ("postgresql+psycopg://", "postgresql+asyncpg://", "postgres+psycopg://"):
        if database_url.startswith(prefix):
            return "postgresql://" + database_url[len(prefix) :]
    return database_url


class LangGraphPersistence:
    """Manages lifecycle of ``AsyncPostgresSaver`` and ``AsyncPostgresStore``."""

    def __init__(
        self,
        conninfo: str,
        *,
        min_size: int = 1,
        max_size: int = 10,
    ) -> None:
        self.conninfo = conninfo
        self.min_size = min_size
        self.max_size = max_size
        self._pool: AsyncConnectionPool[Any] | None = None
        self._checkpointer: AsyncPostgresSaver | None = None
        self._store: AsyncPostgresStore | None = None

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        min_size: int = 1,
        max_size: int = 10,
    ) -> LangGraphPersistence:
        cfg = settings or get_settings()
        return cls(
            conninfo=to_psycopg_conninfo(cfg.database_url),
            min_size=min_size,
            max_size=max_size,
        )

    @property
    def checkpointer(self) -> AsyncPostgresSaver:
        if self._checkpointer is None:
            raise RuntimeError("LangGraphPersistence has not been started")
        return self._checkpointer

    @property
    def store(self) -> AsyncPostgresStore:
        if self._store is None:
            raise RuntimeError("LangGraphPersistence has not been started")
        return self._store

    async def startup(self) -> None:
        """Open the shared pool and run idempotent ``setup()`` for both tables."""
        kwargs: dict[str, Any] = {
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
        }
        pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
            conninfo=self.conninfo,
            min_size=self.min_size,
            max_size=self.max_size,
            open=False,
            kwargs=kwargs,
        )
        await pool.open()
        checkpointer = AsyncPostgresSaver(pool)
        store = AsyncPostgresStore(pool)
        await checkpointer.setup()
        await store.setup()
        self._pool = pool
        self._checkpointer = checkpointer
        self._store = store

    async def shutdown(self) -> None:
        """Close the shared connection pool if open."""
        if self._pool is not None:
            await self._pool.close()
        self._pool = None
        self._checkpointer = None
        self._store = None
