"""Workspace CRUD routes with cascading vector/thread/file cleanup."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_owned_workspace, get_session
from app.models import Conversation, Document, User, Workspace
from app.schemas import WorkspaceCreate, WorkspaceResponse

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Workspace:
    workspace = Workspace(owner_id=current_user.id, name=payload.name.strip())
    session.add(workspace)
    await session.commit()
    await session.refresh(workspace)
    return workspace


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[Workspace]:
    stmt = (
        select(Workspace)
        .where(Workspace.owner_id == current_user.id)
        .order_by(Workspace.created_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Workspace:
    return await get_owned_workspace(workspace_id, current_user, session)


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    workspace = await get_owned_workspace(workspace_id, current_user, session)

    docs = (
        await session.execute(select(Document).where(Document.workspace_id == workspace.id))
    ).scalars().all()
    convos = (
        await session.execute(select(Conversation).where(Conversation.workspace_id == workspace.id))
    ).scalars().all()

    qdrant_manager = request.app.state.qdrant_manager
    for doc in docs:
        await qdrant_manager.delete_document_chunks(str(doc.id), workspace_id=str(workspace.id))
        Path(doc.file_path).unlink(missing_ok=True)

    checkpointer = request.app.state.checkpointer
    if checkpointer is not None and hasattr(checkpointer, "adelete_thread"):
        for convo in convos:
            await checkpointer.adelete_thread(str(convo.id))

    await session.delete(workspace)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
