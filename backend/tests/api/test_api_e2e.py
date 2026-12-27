from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.documents import Document
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.database.postgres import DatabaseManager
from app.database.qdrant import DENSE_VECTOR_SIZE, QdrantVectorStoreManager, deterministic_point_id
from app.embeddings.bge_m3 import EmbeddingOutput, SparseVectorData
from app.main import create_app
from app.models import Base, Chunk, DocumentStatus
from app.models import Document as DocumentModel
from app.retrieval.retriever import HybridRetriever


def _unit_vec(index: int, size: int = DENSE_VECTOR_SIZE) -> list[float]:
    vec = [0.0] * size
    vec[index] = 1.0
    return vec


class _FakeEmbedder:
    def _make(self) -> EmbeddingOutput:
        return EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0]))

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


class _FakeRedis:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, seconds: int) -> bool:
        return True


class _FakeArqPool:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue_job(self, name: str, *args: Any) -> str:
        self.jobs.append((name, args))
        return "job-1"


class _FakeToolCallingChatModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "fake-tool-calling"

    def bind_tools(self, tools: Any, **kwargs: Any) -> _FakeToolCallingChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if messages and isinstance(messages[-1], ToolMessage):
            return ChatResult(
                generations=[
                    ChatGeneration(message=AIMessage(content="Annual leave is 21 days."))
                ]
            )
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "call-ws-1",
                                "name": "search_documents",
                                "args": {"query": "annual leave"},
                            }
                        ],
                    )
                )
            ]
        )

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        if messages and isinstance(messages[-1], ToolMessage):
            for text in ("Annual leave ", "is 21 days."):
                yield ChatGenerationChunk(message=AIMessageChunk(content=text))
        else:
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    tool_calls=[
                        {
                            "id": "call-ws-1",
                            "name": "search_documents",
                            "args": {"query": "annual leave"},
                        }
                    ],
                )
            )


def _build_test_app(
    tmp_path: Path,
    *,
    rate_limit_upload_per_minute: int = 20,
) -> tuple[FastAPI, _FakeArqPool, _FakeRedis, Any]:
    fake_arq = _FakeArqPool()
    fake_redis = _FakeRedis()
    checkpointer = InMemorySaver()
    checkpointer.adelete_thread = AsyncMock()  # type: ignore[method-assign]
    settings = Settings(
        jwt_secret="test-secret-key-for-jwt-signing-at-least-32b",
        upload_dir=str(tmp_path / "uploads"),
        langfuse_enabled=False,
        rate_limit_enabled=True,
        rate_limit_upload_per_minute=rate_limit_upload_per_minute,
        rate_limit_chat_per_minute=30,
    )

    @asynccontextmanager
    async def test_lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        db_manager = DatabaseManager(engine)
        qdrant_client = AsyncQdrantClient(":memory:")
        qdrant_manager = QdrantVectorStoreManager(client=qdrant_client, collection_name="api_test")
        await qdrant_manager.ensure_collection()
        embedder = _FakeEmbedder()
        retriever = HybridRetriever(
            client=qdrant_client,
            embedder=embedder,
            collection_name="api_test",
        )
        app.state.settings = settings
        app.state.db_manager = db_manager
        app.state.qdrant_manager = qdrant_manager
        app.state.checkpointer = checkpointer
        app.state.store = InMemoryStore()
        app.state.arq_pool = fake_arq
        app.state.redis = fake_redis
        app.state.retriever = retriever
        app.state.llm_model = _FakeToolCallingChatModel()
        try:
            yield
        finally:
            await qdrant_manager.close()
            await db_manager.dispose()

    return create_app(lifespan=test_lifespan), fake_arq, fake_redis, checkpointer


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_full_api_auth_isolation_documents_and_websocket_chat(tmp_path: Path) -> None:
    app, fake_arq, _fake_redis, checkpointer = _build_test_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}

        # Register User A (creates default Personal workspace) & login + refresh + me.
        r_reg = client.post(
            "/api/v1/auth/register",
            json={"email": "alice@example.com", "password": "strongpassword1"},
        )
        assert r_reg.status_code == 201
        tokens_a = r_reg.json()
        access_a = tokens_a["access_token"]
        refresh_a = tokens_a["refresh_token"]

        assert client.post(
            "/api/v1/auth/register",
            json={"email": "alice@example.com", "password": "strongpassword1"},
        ).status_code == 409

        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "strongpassword1"},
        )
        assert r_login.status_code == 200
        assert client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_a},
        ).status_code == 200
        assert client.get("/api/v1/auth/me", headers=_auth_header(access_a)).json()["email"] == (
            "alice@example.com"
        )

        # Default workspace exists.
        ws_list = client.get("/api/v1/workspaces", headers=_auth_header(access_a)).json()
        assert len(ws_list) == 1
        ws_a_id = ws_list[0]["id"]

        # Register User B and confirm cross-user isolation.
        access_b = client.post(
            "/api/v1/auth/register",
            json={"email": "bob@example.com", "password": "strongpassword2"},
        ).json()["access_token"]
        assert client.get(f"/api/v1/workspaces/{ws_a_id}", headers=_auth_header(access_b)).status_code == 404

        # Upload a document as User A -> 202 + ARQ job enqueued + UUID filename on disk.
        r_up = client.post(
            "/api/v1/documents",
            headers=_auth_header(access_a),
            data={"workspace_id": ws_a_id},
            files={"file": ("policy.md", b"# Leave\nAnnual leave is 21 days.", "text/markdown")},
        )
        assert r_up.status_code == 202
        doc_data = r_up.json()
        doc_id = doc_data["id"]
        assert doc_data["status"] == DocumentStatus.PENDING.value
        assert len(fake_arq.jobs) == 1
        assert fake_arq.jobs[0] == ("ingest_document_task", (doc_id,))

        # User B cannot access User A's document.
        assert client.get(f"/api/v1/documents/{doc_id}", headers=_auth_header(access_b)).status_code == 404
        assert client.get(f"/api/v1/documents/{doc_id}/status", headers=_auth_header(access_a)).status_code == 200

        # Mark document failed, then verify retry re-enqueues it.
        import asyncio

        async def _mark_failed_and_seed_chunk() -> None:
            async with app.state.db_manager.session() as session:
                doc_row = await session.get(DocumentModel, uuid.UUID(doc_id))
                assert doc_row is not None
                doc_row.status = DocumentStatus.FAILED.value
                vec_id = deterministic_point_id(doc_id, 0)
                session.add(
                    Chunk(
                        document_id=doc_row.id,
                        chunk_index=0,
                        text="Annual leave is 21 days.",
                        page_start=4,
                        page_end=4,
                        section="Annual Leave",
                        language="en",
                        vector_id=vec_id,
                    )
                )
                await session.commit()
            await app.state.qdrant_manager.upsert_chunks(
                [
                    Document(
                        page_content="Annual leave is 21 days.",
                        metadata={
                            "chunk_id": deterministic_point_id(doc_id, 0),
                            "document_id": doc_id,
                            "workspace_id": ws_a_id,
                            "chunk_index": 0,
                            "file_name": "policy.md",
                            "page_start": 4,
                            "page_end": 4,
                            "section": "Annual Leave",
                        },
                    )
                ],
                [EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0]))],
            )

        asyncio.run(_mark_failed_and_seed_chunk())
        r_retry = client.post(f"/api/v1/documents/{doc_id}/retry", headers=_auth_header(access_a))
        assert r_retry.status_code == 202
        assert len(fake_arq.jobs) == 2

        # Create conversation & test WebSocket auth rejection for User B.
        convo_id = client.post(
            "/api/v1/conversations",
            headers=_auth_header(access_a),
            json={"workspace_id": ws_a_id, "title": "Leave policy"},
        ).json()["id"]

        try:
            with client.websocket_connect(f"/api/v1/ws/conversations/{convo_id}?token={access_b}") as ws:
                ws.receive_json()
                raise AssertionError("Expected WebSocket close for unauthorized user")
        except WebSocketDisconnect as exc:
            assert exc.code == 4403

        # WebSocket chat as User A -> streams real events and persists steps + sources.
        with client.websocket_connect(f"/api/v1/ws/conversations/{convo_id}?token={access_a}") as ws:
            ws.send_json({"type": "message", "question": "What is annual leave?"})
            received: list[dict[str, Any]] = []
            while True:
                msg = ws.receive_json()
                received.append(msg)
                if msg["event"] == "done":
                    break
        events = [item["event"] for item in received]
        assert "tool_start" in events
        assert "sources" in events
        assert "tool_end" in events
        assert "token" in events
        assert received[-1]["data"]["message_id"]

        # History endpoint returns user + assistant messages with persisted steps & sources.
        history = client.get(
            f"/api/v1/conversations/{convo_id}/messages",
            headers=_auth_header(access_a),
        ).json()
        assert len(history) == 2
        assert history[0]["role"] == "user"
        assert history[1]["role"] == "assistant"
        assert "21 days" in history[1]["content"]
        assert history[1]["steps"][0]["name"] == "search_documents"
        assert history[1]["sources"][0]["file_name"] == "policy.md"

        # Deleting conversation calls checkpointer.adelete_thread.
        assert (
            client.delete(
                f"/api/v1/conversations/{convo_id}",
                headers=_auth_header(access_a),
            ).status_code
            == 204
        )
        checkpointer.adelete_thread.assert_awaited_once_with(convo_id)

        # Deleting document succeeds.
        assert (
            client.delete(f"/api/v1/documents/{doc_id}", headers=_auth_header(access_a)).status_code
            == 204
        )


def test_upload_rate_limit_returns_429(tmp_path: Path) -> None:
    app, _fake_arq, _fake_redis, _checkpointer = _build_test_app(
        tmp_path,
        rate_limit_upload_per_minute=1,
    )
    with TestClient(app) as client:
        access = client.post(
            "/api/v1/auth/register",
            json={"email": "ratelimit@example.com", "password": "strongpassword1"},
        ).json()["access_token"]
        ws_id = client.get("/api/v1/workspaces", headers=_auth_header(access)).json()[0]["id"]

        r1 = client.post(
            "/api/v1/documents",
            headers=_auth_header(access),
            data={"workspace_id": ws_id},
            files={"file": ("a.md", b"# Hello\nworld", "text/markdown")},
        )
        assert r1.status_code == 202
        r2 = client.post(
            "/api/v1/documents",
            headers=_auth_header(access),
            data={"workspace_id": ws_id},
            files={"file": ("b.md", b"# Hello\nagain", "text/markdown")},
        )
        assert r2.status_code == 429


def test_upload_document_url_validation_and_delete(tmp_path: Path, monkeypatch: Any) -> None:
    app, fake_arq, _fake_redis, _checkpointer = _build_test_app(tmp_path)
    with TestClient(app) as client:
        access = client.post(
            "/api/v1/auth/register",
            json={"email": "urluser@example.com", "password": "strongpassword1"},
        ).json()["access_token"]
        ws_id = client.get("/api/v1/workspaces", headers=_auth_header(access)).json()[0]["id"]

        # Blocked loopback URL is rejected by the SSRF guard.
        r_blocked = client.post(
            "/api/v1/documents/url",
            headers=_auth_header(access),
            json={"workspace_id": ws_id, "url": "http://127.0.0.1/secret"},
        )
        assert r_blocked.status_code == 400

        # Valid URL (mock DNS/network guard) is accepted, enqueued, and cleanly deleted.
        monkeypatch.setattr("app.api.routes.documents.validate_url", lambda _url, _settings: None)
        r_ok = client.post(
            "/api/v1/documents/url",
            headers=_auth_header(access),
            json={"workspace_id": ws_id, "url": "https://example.com/guide.pdf"},
        )
        assert r_ok.status_code == 202
        data = r_ok.json()
        assert data["file_type"] == "url"
        assert data["status"] == DocumentStatus.PENDING.value
        assert data["file_name"] == "guide.pdf"
        assert fake_arq.jobs == [("ingest_document_task", (data["id"],))]

        r_del = client.delete(
            f"/api/v1/documents/{data['id']}",
            headers=_auth_header(access),
        )
        assert r_del.status_code == 204
