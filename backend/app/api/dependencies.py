"""Shared FastAPI dependencies, ownership guards, and Redis rate limiting."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import TokenError, decode_token
from app.models import Conversation, Document, User, Workspace

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.db_manager.session() as session:
        yield session


async def authenticate_user_from_token(
    token: str | None,
    session: AsyncSession,
    settings: Settings,
) -> User | None:
    """Resolve an active ``User`` from a raw access JWT, or return ``None``."""
    if not token:
        return None
    try:
        user_id = decode_token(token, settings, expected_type="access")
    except TokenError:
        return None
    return await session.get(User, user_id)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> User:
    token = credentials.credentials if credentials is not None else None
    user = await authenticate_user_from_token(token, session, settings)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing authentication credentials",
        )
    return user


async def get_owned_workspace(
    workspace_id: uuid.UUID,
    current_user: User,
    session: AsyncSession,
) -> Workspace:
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None or workspace.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return workspace


async def get_owned_document(
    document_id: uuid.UUID,
    current_user: User,
    session: AsyncSession,
) -> Document:
    stmt = (
        select(Document)
        .join(Workspace, Document.workspace_id == Workspace.id)
        .where(Document.id == document_id, Workspace.owner_id == current_user.id)
    )
    doc = (await session.execute(stmt)).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return doc


async def get_owned_conversation(
    conversation_id: uuid.UUID,
    current_user: User,
    session: AsyncSession,
) -> Conversation:
    stmt = (
        select(Conversation)
        .join(Workspace, Conversation.workspace_id == Workspace.id)
        .where(Conversation.id == conversation_id, Workspace.owner_id == current_user.id)
    )
    conversation = (await session.execute(stmt)).scalar_one_or_none()
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )
    return conversation


async def enforce_rate_limit(
    redis: Any,
    *,
    key: str,
    limit: int,
    window_seconds: int = 60,
    enabled: bool = True,
) -> None:
    """Apply a simple Redis fixed-window rate limit (INCR + EXPIRE)."""
    if not enabled or redis is None:
        return
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window_seconds)
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
        )
