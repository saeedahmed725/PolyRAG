"""API request/response Pydantic schemas."""

from __future__ import annotations

from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.schemas.chat import (
    ConversationCreate,
    ConversationResponse,
    MessageResponse,
    MessageSourceResponse,
)
from app.schemas.document import DocumentResponse, DocumentStatusResponse, DocumentUrlCreate
from app.schemas.workspace import WorkspaceCreate, WorkspaceResponse

__all__ = [
    "ConversationCreate",
    "ConversationResponse",
    "DocumentResponse",
    "DocumentStatusResponse",
    "DocumentUrlCreate",
    "LoginRequest",
    "MessageResponse",
    "MessageSourceResponse",
    "RefreshRequest",
    "RegisterRequest",
    "TokenResponse",
    "UserResponse",
    "WorkspaceCreate",
    "WorkspaceResponse",
]
