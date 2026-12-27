"""Conversation REST routes and WebSocket streaming chat endpoint."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from langchain_core.messages import AIMessage
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    authenticate_user_from_token,
    enforce_rate_limit,
    get_current_user,
    get_owned_conversation,
    get_owned_workspace,
    get_session,
)
from app.models import Chunk, Conversation, Document, Message, MessageRole, MessageSource, User
from app.rag.chain import RetrievalContext, build_chat_model, build_rag_agent
from app.rag.observability import build_agent_run_config
from app.rag.streaming import StreamSummary, stream_agent_events
from app.schemas import (
    ConversationCreate,
    ConversationResponse,
    MessageResponse,
    MessageSourceResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["conversations"])


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Conversation:
    workspace = await get_owned_workspace(payload.workspace_id, current_user, session)
    convo = Conversation(workspace_id=workspace.id, title=payload.title.strip())
    session.add(convo)
    await session.commit()
    await session.refresh(convo)
    return convo


@router.get("/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[Conversation]:
    workspace = await get_owned_workspace(workspace_id, current_user, session)
    stmt = (
        select(Conversation)
        .where(Conversation.workspace_id == workspace.id)
        .order_by(Conversation.updated_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Conversation:
    return await get_owned_conversation(conversation_id, current_user, session)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    convo = await get_owned_conversation(conversation_id, current_user, session)
    checkpointer = request.app.state.checkpointer
    if checkpointer is not None and hasattr(checkpointer, "adelete_thread"):
        await checkpointer.adelete_thread(str(convo.id))
    await session.delete(convo)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[MessageResponse]:
    convo = await get_owned_conversation(conversation_id, current_user, session)
    msgs = (
        await session.execute(
            select(Message)
            .where(Message.conversation_id == convo.id)
            .order_by(Message.created_at.asc())
        )
    ).scalars().all()
    if not msgs:
        return []

    msg_ids = [m.id for m in msgs]
    src_rows = (
        await session.execute(
            select(MessageSource, Chunk, Document.file_name)
            .outerjoin(Chunk, MessageSource.chunk_id == Chunk.id)
            .outerjoin(Document, Chunk.document_id == Document.id)
            .where(MessageSource.message_id.in_(msg_ids))
        )
    ).all()

    sources_by_msg: dict[uuid.UUID, list[MessageSourceResponse]] = {m.id: [] for m in msgs}
    for src, chunk, file_name in src_rows:
        sources_by_msg[src.message_id].append(
            MessageSourceResponse(
                chunk_id=src.chunk_id,
                document_id=chunk.document_id if chunk else None,
                file_name=file_name,
                page_start=chunk.page_start if chunk else None,
                page_end=chunk.page_end if chunk else None,
                section=chunk.section if chunk else None,
                excerpt=chunk.text[:400] if chunk else None,
                text=chunk.text if chunk else None,
                retrieval_score=src.retrieval_score,
            )
        )

    return [
        MessageResponse(
            id=m.id,
            conversation_id=m.conversation_id,
            role=m.role,
            content=m.content,
            steps=m.steps,
            sources=sources_by_msg.get(m.id, []),
            created_at=m.created_at,
        )
        for m in msgs
    ]


async def _persist_turn_result(
    session_factory: Any,
    conversation_id: uuid.UUID,
    summary: StreamSummary,
) -> uuid.UUID:
    async with session_factory() as session:
        assistant_msg = Message(
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT.value,
            content=summary.answer,
            steps=summary.steps,
        )
        session.add(assistant_msg)
        await session.flush()

        for src in summary.sources:
            vector_key = src.get("point_id") or src.get("chunk_id")
            chunk_id: uuid.UUID | None = None
            if vector_key:
                chunk_id = (
                    await session.execute(select(Chunk.id).where(Chunk.vector_id == str(vector_key)))
                ).scalar_one_or_none()
            session.add(
                MessageSource(
                    message_id=assistant_msg.id,
                    chunk_id=chunk_id,
                    retrieval_score=float(src.get("retrieval_score", 0.0)),
                )
            )
        await session.commit()
        return assistant_msg.id


async def _generate_and_send_title(
    *,
    websocket: WebSocket,
    ws_send_lock: asyncio.Lock,
    session_factory: Any,
    conversation_id: uuid.UUID,
    question: str,
    settings: Any,
    injected_model: Any,
) -> None:
    """Generate a short conversation title in parallel without blocking streaming."""
    try:
        model = (
            injected_model
            if injected_model is not None
            else build_chat_model(settings, model_override=settings.title_llm_model)
        )
        prompt = (
            "Generate a concise 3 to 6 word title for this user question in the "
            "exact same language. Return ONLY the title with no quotes or punctuation.\n\n"
            f"Question: {question}"
        )
        response = await model.ainvoke(prompt)
        raw = getattr(response, "content", str(response))
        if isinstance(raw, list):
            raw = " ".join(str(part) for part in raw)
        title = str(raw).strip().strip('"\'').splitlines()[0].strip()[:120]
        if not title:
            return

        async with session_factory() as session:
            convo = await session.get(Conversation, conversation_id)
            if convo is None:
                return
            convo.title = title
            await session.commit()

        async with ws_send_lock:
            await websocket.send_json(
                {
                    "event": "title_updated",
                    "data": {"conversation_id": str(conversation_id), "title": title},
                }
            )
    except Exception:
        logger.warning("Background title generation failed for %s", conversation_id, exc_info=True)


@router.websocket("/ws/conversations/{conversation_id}")
async def chat_websocket(websocket: WebSocket, conversation_id: uuid.UUID) -> None:
    """Real-time bidirectional chat endpoint streaming Deep Agent events."""
    state = websocket.app.state
    settings = state.settings
    token = websocket.query_params.get("token")

    async with state.db_manager.session() as session:
        user = await authenticate_user_from_token(token, session, settings)
        if user is None:
            await websocket.close(code=4401)
            return
        try:
            convo = await get_owned_conversation(conversation_id, user, session)
        except HTTPException:
            await websocket.close(code=4403)
            return
        workspace_id = convo.workspace_id
        user_id = user.id

    await websocket.accept()
    ws_send_lock = asyncio.Lock()
    title_tasks: set[asyncio.Task[None]] = set()

    try:
        while True:
            frame = await websocket.receive_json()
            if isinstance(frame, dict) and frame.get("type") == "ping":
                async with ws_send_lock:
                    await websocket.send_json({"event": "pong", "data": {}})
                continue
            if not isinstance(frame, dict) or frame.get("type") != "message":
                continue
            question = str(frame.get("question") or "").strip()
            if not question:
                async with ws_send_lock:
                    await websocket.send_json({"event": "error", "data": {"detail": "Empty question"}})
                continue

            try:
                await enforce_rate_limit(
                    state.redis,
                    key=f"ratelimit:chat:{user_id}",
                    limit=settings.rate_limit_chat_per_minute,
                    enabled=settings.rate_limit_enabled,
                )
            except HTTPException as exc:
                async with ws_send_lock:
                    await websocket.send_json({"event": "error", "data": {"detail": exc.detail}})
                continue

            raw_doc_ids = frame.get("document_ids")
            document_ids = (
                tuple(str(doc_id) for doc_id in raw_doc_ids)
                if isinstance(raw_doc_ids, list) and raw_doc_ids
                else None
            )

            async with state.db_manager.session() as session:
                existing_count = (
                    await session.execute(
                        select(func.count(Message.id)).where(
                            Message.conversation_id == conversation_id
                        )
                    )
                ).scalar_one()
                session.add(
                    Message(
                        conversation_id=conversation_id,
                        role=MessageRole.USER.value,
                        content=question,
                    )
                )
                await session.commit()

            context = RetrievalContext(
                workspace_id=str(workspace_id),
                user_id=str(user_id),
                document_ids=document_ids,
            )
            agent = build_rag_agent(
                retriever=state.retriever,
                context=context,
                model=state.llm_model,
                checkpointer=state.checkpointer,
                store=state.store,
                settings=settings,
            )
            run_config = build_agent_run_config(
                thread_id=str(conversation_id),
                context=context,
                settings=settings,
            )
            summary = StreamSummary()
            cancelled = False
            stream_error: Exception | None = None

            async def _consume_stream(
                run_agent: Any = agent,
                run_question: str = question,
                cfg: dict[str, Any] = run_config,
                out_summary: StreamSummary = summary,
            ) -> None:
                async for event_name, payload in stream_agent_events(
                    run_agent,
                    run_question,
                    config=cfg,
                    summary=out_summary,
                ):
                    if event_name == "done":
                        continue
                    async with ws_send_lock:
                        await websocket.send_json({"event": event_name, "data": payload})

            async def _watch_cancel(target_task: asyncio.Task[None]) -> None:
                while not target_task.done():
                    msg = await websocket.receive_json()
                    if isinstance(msg, dict) and msg.get("type") == "ping":
                        async with ws_send_lock:
                            await websocket.send_json({"event": "pong", "data": {}})
                        continue
                    if isinstance(msg, dict) and msg.get("type") == "cancel":
                        target_task.cancel()
                        return

            stream_task = asyncio.create_task(_consume_stream())
            cancel_task = asyncio.create_task(_watch_cancel(stream_task))
            try:
                await stream_task
            except asyncio.CancelledError:
                cancelled = True
                if summary.answer and state.checkpointer is not None:
                    try:
                        await agent.aupdate_state(
                            run_config,
                            {
                                "messages": [
                                    AIMessage(
                                        content=summary.answer,
                                        additional_kwargs={"cancelled": True},
                                    )
                                ]
                            },
                        )
                    except Exception:  # noqa: BLE001 - best-effort partial state sync
                        logger.debug("Could not sync cancelled partial message to state")
            except Exception as exc:
                logger.exception("Agent stream failed for conversation %s", conversation_id)
                stream_error = exc
            finally:
                cancel_task.cancel()
                await asyncio.gather(cancel_task, return_exceptions=True)

            if stream_error is not None:
                async with ws_send_lock:
                    await websocket.send_json({"event": "error", "data": {"detail": str(stream_error)}})
                continue

            message_id = await _persist_turn_result(
                state.db_manager.session_factory,
                conversation_id,
                summary,
            )
            async with ws_send_lock:
                await websocket.send_json(
                    {
                        "event": "done",
                        "data": {
                            "message_id": str(message_id),
                            "cancelled": cancelled,
                            "steps": summary.steps,
                            "sources": summary.sources,
                        },
                    }
                )

            # Generate title after the first turn completes to avoid concurrent provider throttling.
            if existing_count == 0 and not cancelled:
                task = asyncio.create_task(
                    _generate_and_send_title(
                        websocket=websocket,
                        ws_send_lock=ws_send_lock,
                        session_factory=state.db_manager.session_factory,
                        conversation_id=conversation_id,
                        question=question,
                        settings=settings,
                        injected_model=state.llm_model,
                    )
                )
                title_tasks.add(task)
                task.add_done_callback(title_tasks.discard)
    except WebSocketDisconnect:
        return
    finally:
        for task in title_tasks:
            task.cancel()
        if title_tasks:
            await asyncio.gather(*title_tasks, return_exceptions=True)
