from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.documents import Document
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import create_async_engine

from app.database.postgres import create_session_factory
from app.database.qdrant import DENSE_VECTOR_SIZE, QdrantVectorStoreManager
from app.embeddings.bge_m3 import EmbeddingOutput, SparseVectorData
from app.models import Base, Conversation, Message, MessageRole, User, Workspace
from app.rag.chain import RetrievalContext, build_rag_agent
from app.rag.streaming import StreamSummary, stream_agent_events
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


class _FakeToolCallingChatModel(BaseChatModel):
    """Deterministic chat model that calls ``search_documents`` once per turn."""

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
                                "id": "call-search-1",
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
                            "id": "call-search-1",
                            "name": "search_documents",
                            "args": {"query": "annual leave"},
                        }
                    ],
                )
            )


@pytest.mark.asyncio
async def test_deep_agent_streams_real_events_and_persists_steps() -> None:
    client = AsyncQdrantClient(":memory:")
    manager = QdrantVectorStoreManager(client=client, collection_name="agent_test")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        await manager.ensure_collection()
        await manager.upsert_chunks(
            [
                Document(
                    page_content="Employees get 21 days annual leave.",
                    metadata={
                        "chunk_id": "chunk-1",
                        "document_id": "doc-1",
                        "workspace_id": "ws-1",
                        "chunk_index": 0,
                        "file_name": "company_policy.pdf",
                        "page_start": 4,
                        "page_end": 4,
                        "section": "Annual Leave",
                    },
                )
            ],
            [EmbeddingOutput(dense=_unit_vec(0), sparse=SparseVectorData([10], [1.0]))],
        )

        retriever = HybridRetriever(
            client=client,
            embedder=_FakeEmbedder(),
            collection_name="agent_test",
        )
        agent = build_rag_agent(
            retriever=retriever,
            context=RetrievalContext(workspace_id="ws-1", user_id="user-1"),
            model=_FakeToolCallingChatModel(),
            checkpointer=InMemorySaver(),
            store=InMemoryStore(),
        )

        summary = StreamSummary()
        events = [
            ev
            async for ev in stream_agent_events(
                agent,
                "ما هي سياسة الإجازات السنوية؟",
                thread_id="conv-1",
                summary=summary,
            )
        ]
        event_names = [name for name, _ in events]
        assert "tool_start" in event_names
        assert "sources" in event_names
        assert "tool_end" in event_names
        assert "token" in event_names
        assert event_names[-1] == "done"

        assert "21 days" in summary.answer
        assert len(summary.sources) == 1
        assert summary.sources[0]["file_name"] == "company_policy.pdf"
        assert len(summary.steps) == 1
        assert summary.steps[0]["type"] == "tool_call"
        assert summary.steps[0]["name"] == "search_documents"
        assert summary.steps[0]["sources_count"] == 1

        # Persist steps into Message and verify round-trip.
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = create_session_factory(engine)
        async with session_factory() as session:
            user = User(email="test@example.com", password_hash="hashed")
            ws = Workspace(owner=user, name="Personal")
            convo = Conversation(workspace=ws, title="Leave")
            msg = Message(
                conversation=convo,
                role=MessageRole.ASSISTANT.value,
                content=summary.answer,
                steps=summary.steps,
            )
            session.add_all([user, ws, convo, msg])
            await session.commit()
            msg_id = msg.id

        async with session_factory() as session:
            saved = await session.get(Message, msg_id)
            assert saved is not None
            assert saved.steps == summary.steps
    finally:
        await manager.close()
        await engine.dispose()
