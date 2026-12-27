"""Pydantic schemas for conversation and message endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    workspace_id: uuid.UUID
    title: str = Field(default="New conversation", min_length=1, max_length=512)


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageSourceResponse(BaseModel):
    chunk_id: uuid.UUID | None
    document_id: uuid.UUID | None = None
    file_name: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    section: str | None = None
    excerpt: str | None = None
    text: str | None = None
    retrieval_score: float


class MessageResponse(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    steps: list[dict[str, Any]] | None = None
    sources: list[MessageSourceResponse] = Field(default_factory=list)
    created_at: datetime
