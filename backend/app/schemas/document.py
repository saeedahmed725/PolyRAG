"""Pydantic schemas for document endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentUrlCreate(BaseModel):
    workspace_id: uuid.UUID
    url: str = Field(min_length=1, max_length=1024)


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    file_name: str
    file_type: str
    file_size: int
    status: str
    processing_stage: str
    detected_language: str | None
    error_message: str | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class DocumentStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    processing_stage: str
    chunk_count: int
    error_message: str | None
    updated_at: datetime
