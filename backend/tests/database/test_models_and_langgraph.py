from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.database.langgraph import LangGraphPersistence, to_psycopg_conninfo
from app.database.postgres import create_session_factory
from app.models import (
    Base,
    Chunk,
    Conversation,
    Document,
    DocumentStatus,
    Message,
    MessageRole,
    MessageSource,
    ProcessingStage,
    User,
    Workspace,
)


def _enable_sqlite_fks(engine) -> None:
    @event.listens_for(engine.sync_engine, "connect")
    def _set_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@pytest.mark.asyncio
async def test_models_crud_constraints_and_cascade_delete() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    _enable_sqlite_fks(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            user = User(email="alice@example.com", password_hash="hashed")
            ws = Workspace(owner=user, name="Personal")
            doc = Document(
                workspace=ws,
                file_name="policy.pdf",
                file_type="pdf",
                file_path="/tmp/policy.pdf",
                file_size=1234,
                content_hash="abc123",
            )
            chunk0 = Chunk(
                document=doc,
                chunk_index=0,
                text="Annual leave is 21 days.",
                page_start=4,
                page_end=4,
                section="Leave",
                language="en",
                vector_id="vec-0",
            )
            convo = Conversation(workspace=ws, title="Leave question")
            msg = Message(
                conversation=convo,
                role=MessageRole.ASSISTANT.value,
                content="Employees get 21 days.",
            )
            src = MessageSource(message=msg, chunk_id=None, retrieval_score=0.89)
            session.add_all([user, ws, doc, chunk0, convo, msg, src])
            await session.commit()

            assert doc.status == DocumentStatus.PENDING.value
            assert doc.processing_stage == ProcessingStage.QUEUED.value
            assert doc.chunk_count == 0
            doc_id = doc.id
            ws_id = ws.id

        # Unique constraint on (document_id, chunk_index).
        async with session_factory() as session:
            dup = Chunk(
                document_id=doc_id,
                chunk_index=0,
                text="duplicate",
                vector_id="vec-dup",
            )
            session.add(dup)
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

        # Cascade delete from Workspace removes Document, Chunk, Conversation, Message, Source.
        async with session_factory() as session:
            ws_db = await session.get(Workspace, ws_id)
            assert ws_db is not None
            await session.delete(ws_db)
            await session.commit()

            assert (await session.execute(select(Document))).scalars().all() == []
            assert (await session.execute(select(Chunk))).scalars().all() == []
            assert (await session.execute(select(Conversation))).scalars().all() == []
            assert (await session.execute(select(Message))).scalars().all() == []
            assert (await session.execute(select(MessageSource))).scalars().all() == []
    finally:
        await engine.dispose()


def test_to_psycopg_conninfo_normalizes_sqlalchemy_prefixes() -> None:
    assert (
        to_psycopg_conninfo("postgresql+psycopg://u:p@localhost:5432/db")
        == "postgresql://u:p@localhost:5432/db"
    )
    assert (
        to_psycopg_conninfo("postgresql+asyncpg://u:p@localhost:5432/db")
        == "postgresql://u:p@localhost:5432/db"
    )
    assert (
        to_psycopg_conninfo("postgresql://u:p@localhost:5432/db")
        == "postgresql://u:p@localhost:5432/db"
    )


@pytest.mark.asyncio
async def test_langgraph_persistence_lifecycle() -> None:
    persistence = LangGraphPersistence("postgresql://u:p@localhost:5432/db", min_size=1, max_size=5)
    with pytest.raises(RuntimeError, match="not been started"):
        _ = persistence.checkpointer
    with pytest.raises(RuntimeError, match="not been started"):
        _ = persistence.store

    fake_pool = AsyncMock()
    fake_saver = MagicMock()
    fake_saver.setup = AsyncMock()
    fake_store = MagicMock()
    fake_store.setup = AsyncMock()

    with (
        patch("app.database.langgraph.AsyncConnectionPool", return_value=fake_pool) as pool_cls,
        patch("app.database.langgraph.AsyncPostgresSaver", return_value=fake_saver),
        patch("app.database.langgraph.AsyncPostgresStore", return_value=fake_store),
    ):
        await persistence.startup()
        _, kwargs = pool_cls.call_args
        assert kwargs["kwargs"]["autocommit"] is True
        assert kwargs["kwargs"]["prepare_threshold"] == 0
        fake_pool.open.assert_awaited_once()
        fake_saver.setup.assert_awaited_once()
        fake_store.setup.assert_awaited_once()
        assert persistence.checkpointer is fake_saver
        assert persistence.store is fake_store

        await persistence.shutdown()
        fake_pool.close.assert_awaited_once()
